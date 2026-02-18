from flask import Flask, render_template, request, redirect, url_for, flash, jsonify
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from flask_admin import Admin
from flask_admin.contrib.sqla import ModelView
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from slugify import slugify
from datetime import datetime
import os
import json
from sqlalchemy import func, or_

app = Flask(__name__)
app.config['SECRET_KEY'] = 'super-secret-key-change-in-production-2026'
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///tenantreviews.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['UPLOAD_FOLDER'] = 'static/uploads'
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024

os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
db = SQLAlchemy(app)
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'

# MODELS
class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(150), unique=True, nullable=False)
    password = db.Column(db.String(150), nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class Landlord(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    full_name = db.Column(db.String(255), nullable=False)
    company_name = db.Column(db.String(255), nullable=True)
    primary_city = db.Column(db.String(100), nullable=False)
    primary_postcode = db.Column(db.String(10), nullable=True)
    slug = db.Column(db.String(255), unique=True, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    reviews = db.relationship('Review', backref='landlord_obj', lazy=True)

    def generate_slug(self):
        return slugify(f"{self.full_name}-{self.primary_city}")

class Review(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    landlord_id = db.Column(db.Integer, db.ForeignKey('landlord.id'), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    rating_communication = db.Column(db.Integer, nullable=False)
    rating_repairs = db.Column(db.Integer, nullable=False)
    rating_cleanliness = db.Column(db.Integer, nullable=False)
    rating_deposit = db.Column(db.Integer, nullable=False)
    rating_respect = db.Column(db.Integer, nullable=False)
    comment = db.Column(db.Text, nullable=True)
    evidence_files = db.Column(db.Text, default='[]')
    moderation_status = db.Column(db.String(20), default='pending')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    @property
    def overall_score(self):
        scores = [self.rating_communication, self.rating_repairs, 
                 self.rating_cleanliness, self.rating_deposit, self.rating_respect]
        return round(sum(scores) / 5, 1)

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

# ADMIN VIEWS - FIXED
class SecureModelView(ModelView):
    def is_accessible(self):
        return True  # No login required for now

class LandlordView(SecureModelView):
    column_list = ['full_name', 'primary_city', 'company_name', 'slug', 'created_at']
    form_columns = ['full_name', 'company_name', 'primary_city', 'primary_postcode']
    column_searchable_list = ['full_name', 'primary_city']
    column_filters = ['primary_city']

    def on_model_change(self, form, model, is_created):
        if model.slug is None or model.slug == '':
            model.slug = model.generate_slug()

class ReviewView(SecureModelView):
    column_list = ['landlord_obj', 'overall_score', 'moderation_status', 'created_at']
    column_filters = ['moderation_status']
    column_searchable_list = ['comment']

# ADMIN SETUP
admin = Admin(app, name='UK Landlord Reviews Admin', template_mode='bootstrap4')
admin.add_view(LandlordView(Landlord, db.session))
admin.add_view(ReviewView(Review, db.session))

# ROUTES
@app.route('/')
def home():
    return render_template('home.html')

@app.route('/search')
def search():
    query = request.args.get('q', '').strip()
    landlords = []
    if query:
        landlords = Landlord.query.filter(
            or_(
                Landlord.full_name.contains(query),
                Landlord.primary_city.contains(query),
                Landlord.primary_postcode.contains(query)
            )
        ).limit(20).all()
    return render_template('search.html', landlords=landlords, query=query)

@app.route('/landlord/<slug>')
def landlord_detail(slug):
    landlord = Landlord.query.filter_by(slug=slug).first_or_404()
    approved_reviews = Review.query.filter_by(
        landlord_id=landlord.id,
        moderation_status='approved'
    ).order_by(Review.created_at.desc()).all()

    # Decode evidence_files JSON once here
    for r in approved_reviews:
        try:
            r.evidence_list = json.loads(r.evidence_files or '[]')
        except Exception:
            r.evidence_list = []

    avg_score = db.session.query(func.avg(
        (Review.rating_communication + Review.rating_repairs +
         Review.rating_cleanliness + Review.rating_deposit + Review.rating_respect) / 5.0
    )).filter(
        Review.landlord_id == landlord.id,
        Review.moderation_status == 'approved'
    ).scalar()

    avg_score = round(float(avg_score), 1) if avg_score else None

    return render_template(
        'landlord_detail.html',
        landlord=landlord,
        reviews=approved_reviews,
        avg_score=avg_score
    )


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        user = User.query.filter_by(email=request.form['email']).first()
        if user and check_password_hash(user.password, request.form['password']):
            login_user(user)
            return redirect(url_for('home'))
        flash('Invalid email or password')
    return render_template('login.html')

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        if User.query.filter_by(email=request.form['email']).first():
            flash('Email already registered')
        else:
            user = User(
                email=request.form['email'],
                password=generate_password_hash(request.form['password'])
            )
            db.session.add(user)
            db.session.commit()
            flash('Account created! Please login.')
            return redirect(url_for('login'))
    return render_template('register.html')

@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('home'))

@app.route('/reviews/new/<int:landlord_id>', methods=['GET', 'POST'])
@login_required
def new_review(landlord_id):
    landlord = Landlord.query.get_or_404(landlord_id)
    if request.method == 'POST':
        evidence_files = []
        if 'evidence_files' in request.files:
            files = request.files.getlist('evidence_files')
            for file in files:
                if file and file.filename:
                    filename = secure_filename(file.filename)
                    filepath = os.path.join(app.config['UPLOAD_FOLDER'], f"{datetime.now().strftime('%Y%m%d%H%M%S')}_{filename}")
                    file.save(filepath)
                    evidence_files.append(os.path.basename(filepath))
        
        review = Review(
            landlord_id=landlord.id,
            user_id=current_user.id,
            rating_communication=int(request.form['communication']),
            rating_repairs=int(request.form['repairs']),
            rating_cleanliness=int(request.form['cleanliness']),
            rating_deposit=int(request.form['deposit']),
            rating_respect=int(request.form['respect']),
            comment=request.form.get('comment', ''),
            evidence_files=json.dumps(evidence_files),
            moderation_status='pending'
        )
        db.session.add(review)
        db.session.commit()
        flash('Review submitted for moderation!')
        return redirect(url_for('landlord_detail', slug=landlord.slug))
    
    return render_template('new_review.html', landlord=landlord)

if __name__ == '__main__':
    with app.app_context():
        db.create_all()
    app.run(debug=True, host='127.0.0.1', port=5000)

