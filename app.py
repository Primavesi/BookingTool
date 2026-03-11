from flask import (
    Flask, render_template, request, redirect, url_for,
    flash, send_file, jsonify, abort
)
from flask_sqlalchemy import SQLAlchemy
from flask_login import (
    LoginManager, UserMixin, login_user, logout_user,
    login_required, current_user
)
from werkzeug.security import generate_password_hash, check_password_hash
from icalendar import Calendar, Event, vText
from datetime import datetime, date, time, timedelta
import uuid
import os
import io

app = Flask(__name__)
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'change-me-in-production')
app.config['SQLALCHEMY_DATABASE_URI'] = os.environ.get(
    'DATABASE_URL', 'sqlite:///booking.db'
)
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = 'admin_login'
login_manager.login_message = 'Please log in to access the admin area.'
login_manager.login_message_category = 'warning'

MAX_OPTIONS_PER_TEST = 150


# ---------------------------------------------------------------------------
# Models
# ---------------------------------------------------------------------------

class Admin(db.Model, UserMixin):
    __tablename__ = 'admins'

    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    tests = db.relationship(
        'Test', backref='admin', lazy=True, cascade='all, delete-orphan'
    )

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)


class Test(db.Model):
    __tablename__ = 'tests'

    id = db.Column(db.Integer, primary_key=True)
    admin_id = db.Column(db.Integer, db.ForeignKey('admins.id'), nullable=False)
    name = db.Column(db.String(200), nullable=False)
    location_name = db.Column(db.String(200), nullable=False)
    street = db.Column(db.String(200), nullable=False)
    house_number = db.Column(db.String(20), nullable=False)
    postal_code = db.Column(db.String(20), nullable=False)
    city = db.Column(db.String(100), nullable=False)
    google_maps_link = db.Column(db.String(500), nullable=False)
    options = db.relationship(
        'TestOption', backref='test', lazy=True,
        cascade='all, delete-orphan',
        order_by='TestOption.date'
    )

    @property
    def full_address(self):
        return f"{self.street} {self.house_number}, {self.postal_code} {self.city}"

    @property
    def available_dates(self):
        dates = sorted(set(
            opt.date for opt in self.options
            if opt.has_available_slots
        ))
        return dates

    @property
    def total_slots(self):
        return sum(len(opt.slots) for opt in self.options)

    @property
    def booked_slots(self):
        return sum(
            sum(1 for s in opt.slots if s.is_booked)
            for opt in self.options
        )


class TestOption(db.Model):
    __tablename__ = 'test_options'

    id = db.Column(db.Integer, primary_key=True)
    test_id = db.Column(db.Integer, db.ForeignKey('tests.id'), nullable=False)
    date = db.Column(db.Date, nullable=False)
    duration_minutes = db.Column(db.Integer, nullable=False)
    room = db.Column(db.String(100), nullable=False)
    slots = db.relationship(
        'TimeSlot', backref='option', lazy=True,
        cascade='all, delete-orphan',
        order_by='TimeSlot.start_time'
    )

    @property
    def available_slots(self):
        return [s for s in self.slots if not s.is_booked]

    @property
    def has_available_slots(self):
        return bool(self.available_slots)

    @property
    def date_display(self):
        return self.date.strftime('%d/%m/%Y')


class TimeSlot(db.Model):
    __tablename__ = 'time_slots'

    id = db.Column(db.Integer, primary_key=True)
    option_id = db.Column(db.Integer, db.ForeignKey('test_options.id'), nullable=False)
    start_time = db.Column(db.Time, nullable=False)
    is_booked = db.Column(db.Boolean, default=False, nullable=False)
    tester_name = db.Column(db.String(200))
    tester_email = db.Column(db.String(200))
    booking_token = db.Column(db.String(100), unique=True)
    booked_at = db.Column(db.DateTime)

    @property
    def end_time(self):
        start_dt = datetime.combine(date.today(), self.start_time)
        end_dt = start_dt + timedelta(minutes=self.option.duration_minutes)
        return end_dt.time()

    @property
    def start_time_display(self):
        return self.start_time.strftime('%H:%M')

    @property
    def end_time_display(self):
        return self.end_time.strftime('%H:%M')


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(Admin, int(user_id))


# ---------------------------------------------------------------------------
# Admin routes
# ---------------------------------------------------------------------------

@app.route('/admin/')
@login_required
def admin_dashboard():
    tests = Test.query.filter_by(admin_id=current_user.id).order_by(Test.name).all()
    return render_template('admin/dashboard.html', tests=tests)


@app.route('/admin/register', methods=['GET', 'POST'])
def admin_register():
    if current_user.is_authenticated:
        return redirect(url_for('admin_dashboard'))

    if request.method == 'POST':
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')
        password_confirm = request.form.get('password_confirm', '')

        error = None
        if not email:
            error = 'Email is required.'
        elif not password:
            error = 'Password is required.'
        elif len(password) < 8:
            error = 'Password must be at least 8 characters.'
        elif password != password_confirm:
            error = 'Passwords do not match.'
        elif Admin.query.filter_by(email=email).first():
            error = 'An account with this email already exists.'

        if error:
            flash(error, 'danger')
        else:
            admin = Admin(email=email)
            admin.set_password(password)
            db.session.add(admin)
            db.session.commit()
            flash('Account created successfully. Please log in.', 'success')
            return redirect(url_for('admin_login'))

    return render_template('admin/register.html')


@app.route('/admin/login', methods=['GET', 'POST'])
def admin_login():
    if current_user.is_authenticated:
        return redirect(url_for('admin_dashboard'))

    if request.method == 'POST':
        email = request.form.get('email', '').strip().lower()
        password = request.form.get('password', '')
        admin = Admin.query.filter_by(email=email).first()

        if admin and admin.check_password(password):
            login_user(admin)
            next_page = request.args.get('next')
            return redirect(next_page or url_for('admin_dashboard'))

        flash('Invalid email or password.', 'danger')

    return render_template('admin/login.html')


@app.route('/admin/logout')
@login_required
def admin_logout():
    logout_user()
    flash('You have been logged out.', 'info')
    return redirect(url_for('admin_login'))


@app.route('/admin/test/new', methods=['GET', 'POST'])
@login_required
def admin_test_new():
    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        location_name = request.form.get('location_name', '').strip()
        street = request.form.get('street', '').strip()
        house_number = request.form.get('house_number', '').strip()
        postal_code = request.form.get('postal_code', '').strip()
        city = request.form.get('city', '').strip()
        google_maps_link = request.form.get('google_maps_link', '').strip()

        error = _validate_test_form(
            name, location_name, street, house_number,
            postal_code, city, google_maps_link
        )
        if error:
            flash(error, 'danger')
        else:
            test = Test(
                admin_id=current_user.id,
                name=name,
                location_name=location_name,
                street=street,
                house_number=house_number,
                postal_code=postal_code,
                city=city,
                google_maps_link=google_maps_link,
            )
            db.session.add(test)
            db.session.commit()
            flash(f'Test "{test.name}" created successfully.', 'success')
            return redirect(url_for('admin_test_detail', test_id=test.id))

    return render_template('admin/test_form.html', test=None)


@app.route('/admin/test/<int:test_id>', methods=['GET'])
@login_required
def admin_test_detail(test_id):
    test = _get_own_test(test_id)
    return render_template('admin/test_detail.html', test=test)


@app.route('/admin/test/<int:test_id>/edit', methods=['GET', 'POST'])
@login_required
def admin_test_edit(test_id):
    test = _get_own_test(test_id)

    if request.method == 'POST':
        name = request.form.get('name', '').strip()
        location_name = request.form.get('location_name', '').strip()
        street = request.form.get('street', '').strip()
        house_number = request.form.get('house_number', '').strip()
        postal_code = request.form.get('postal_code', '').strip()
        city = request.form.get('city', '').strip()
        google_maps_link = request.form.get('google_maps_link', '').strip()

        error = _validate_test_form(
            name, location_name, street, house_number,
            postal_code, city, google_maps_link
        )
        if error:
            flash(error, 'danger')
        else:
            test.name = name
            test.location_name = location_name
            test.street = street
            test.house_number = house_number
            test.postal_code = postal_code
            test.city = city
            test.google_maps_link = google_maps_link
            db.session.commit()
            flash('Test updated successfully.', 'success')
            return redirect(url_for('admin_test_detail', test_id=test.id))

    return render_template('admin/test_form.html', test=test)


@app.route('/admin/test/<int:test_id>/delete', methods=['POST'])
@login_required
def admin_test_delete(test_id):
    test = _get_own_test(test_id)
    name = test.name
    db.session.delete(test)
    db.session.commit()
    flash(f'Test "{name}" deleted.', 'success')
    return redirect(url_for('admin_dashboard'))


@app.route('/admin/test/<int:test_id>/option/add', methods=['POST'])
@login_required
def admin_option_add(test_id):
    test = _get_own_test(test_id)

    if len(test.options) >= MAX_OPTIONS_PER_TEST:
        flash(f'Maximum of {MAX_OPTIONS_PER_TEST} options per test reached.', 'danger')
        return redirect(url_for('admin_test_detail', test_id=test_id))

    date_str = request.form.get('date', '').strip()
    duration_str = request.form.get('duration_minutes', '').strip()
    room = request.form.get('room', '').strip()

    error = None
    try:
        opt_date = datetime.strptime(date_str, '%Y-%m-%d').date()
    except (ValueError, TypeError):
        error = 'Invalid date format.'

    try:
        duration = int(duration_str)
        if duration <= 0:
            error = 'Duration must be a positive number.'
    except (ValueError, TypeError):
        error = 'Invalid duration.'

    if not room:
        error = 'Room is required.'

    if error:
        flash(error, 'danger')
    else:
        option = TestOption(
            test_id=test.id,
            date=opt_date,
            duration_minutes=duration,
            room=room,
        )
        db.session.add(option)
        db.session.commit()
        flash('Option added successfully.', 'success')

    return redirect(url_for('admin_test_detail', test_id=test_id))


@app.route('/admin/option/<int:option_id>/delete', methods=['POST'])
@login_required
def admin_option_delete(option_id):
    option = TestOption.query.get_or_404(option_id)
    test = _get_own_test(option.test_id)
    db.session.delete(option)
    db.session.commit()
    flash('Option deleted.', 'success')
    return redirect(url_for('admin_test_detail', test_id=test.id))


@app.route('/admin/option/<int:option_id>/slot/add', methods=['POST'])
@login_required
def admin_slot_add(option_id):
    option = TestOption.query.get_or_404(option_id)
    test = _get_own_test(option.test_id)

    time_str = request.form.get('start_time', '').strip()
    try:
        slot_time = datetime.strptime(time_str, '%H:%M').time()
    except (ValueError, TypeError):
        flash('Invalid time format. Use HH:MM.', 'danger')
        return redirect(url_for('admin_test_detail', test_id=test.id))

    existing = TimeSlot.query.filter_by(
        option_id=option_id, start_time=slot_time
    ).first()
    if existing:
        flash('A slot with this start time already exists for this option.', 'warning')
        return redirect(url_for('admin_test_detail', test_id=test.id))

    slot = TimeSlot(option_id=option_id, start_time=slot_time)
    db.session.add(slot)
    db.session.commit()
    flash('Start time added.', 'success')
    return redirect(url_for('admin_test_detail', test_id=test.id))


@app.route('/admin/slot/<int:slot_id>/download.ics')
@login_required
def admin_slot_download_ics(slot_id):
    slot = TimeSlot.query.get_or_404(slot_id)
    option = slot.option
    test = _get_own_test(option.test_id)

    cal = Calendar()
    cal.add('prodid', '-//Booking Tool//EN')
    cal.add('version', '2.0')
    cal.add('calscale', 'GREGORIAN')
    cal.add('method', 'PUBLISH')

    event = Event()
    event.add('summary', test.name)

    start_dt = datetime.combine(option.date, slot.start_time)
    end_dt = start_dt + timedelta(minutes=option.duration_minutes)
    event.add('dtstart', start_dt)
    event.add('dtend', end_dt)
    event.add('dtstamp', datetime.utcnow())

    location_str = (
        f"{test.location_name}, {test.street} {test.house_number}, "
        f"{test.postal_code} {test.city} – Room: {option.room}"
    )
    event.add('location', vText(location_str))

    description = (
        f"Test: {test.name}\n"
        f"Tester: {slot.tester_name or '–'} ({slot.tester_email or '–'})\n"
        f"Location: {test.location_name}\n"
        f"Address: {test.street} {test.house_number}, {test.postal_code} {test.city}\n"
        f"Room: {option.room}\n"
        f"Google Maps: {test.google_maps_link}\n"
        f"Duration: {option.duration_minutes} minutes"
    )
    event.add('description', vText(description))
    event.add('uid', f"admin-slot-{slot.id}@bookingtool")

    cal.add_component(event)

    ics_data = cal.to_ical()
    buf = io.BytesIO(ics_data)
    buf.seek(0)

    safe_name = "".join(c if c.isalnum() or c in (' ', '-', '_') else '_' for c in test.name)
    filename = f"{safe_name}_{option.date.strftime('%Y-%m-%d')}_{slot.start_time.strftime('%H%M')}.ics"

    return send_file(
        buf,
        mimetype='text/calendar',
        as_attachment=True,
        download_name=filename,
    )


@app.route('/admin/slot/<int:slot_id>/gcal')
@login_required
def admin_slot_gcal(slot_id):
    slot = TimeSlot.query.get_or_404(slot_id)
    option = slot.option
    _get_own_test(option.test_id)
    gcal_url = _build_gcal_url(slot, option, option.test)
    from flask import redirect as flask_redirect
    return flask_redirect(gcal_url)


@app.route('/admin/slot/<int:slot_id>/delete', methods=['POST'])
@login_required
def admin_slot_delete(slot_id):
    slot = TimeSlot.query.get_or_404(slot_id)
    option = slot.option
    test = _get_own_test(option.test_id)
    if slot.is_booked:
        flash('Cannot delete a booked slot.', 'danger')
    else:
        db.session.delete(slot)
        db.session.commit()
        flash('Start time deleted.', 'success')
    return redirect(url_for('admin_test_detail', test_id=test.id))


# ---------------------------------------------------------------------------
# Tester (public) routes
# ---------------------------------------------------------------------------

@app.route('/book/')
def tester_index():
    tests = Test.query.order_by(Test.name).all()
    available_tests = [t for t in tests if t.available_dates]
    return render_template('tester/index.html', tests=available_tests)


@app.route('/book/<int:test_id>')
def tester_book(test_id):
    test = Test.query.get_or_404(test_id)
    available_dates = test.available_dates
    if not available_dates:
        flash('No available slots for this test.', 'warning')
        return redirect(url_for('tester_index'))
    return render_template('tester/book.html', test=test, available_dates=available_dates)


@app.route('/book/<int:test_id>/slots')
def tester_slots(test_id):
    test = Test.query.get_or_404(test_id)
    date_str = request.args.get('date', '')

    try:
        selected_date = datetime.strptime(date_str, '%Y-%m-%d').date()
    except (ValueError, TypeError):
        return jsonify({'error': 'Invalid date'}), 400

    options = TestOption.query.filter_by(
        test_id=test_id, date=selected_date
    ).order_by(TestOption.id).all()

    slots_data = []
    for opt in options:
        for slot in opt.available_slots:
            slots_data.append({
                'slot_id': slot.id,
                'start_time': slot.start_time_display,
                'end_time': slot.end_time_display,
                'room': opt.room,
                'duration': opt.duration_minutes,
            })

    slots_data.sort(key=lambda x: x['start_time'])
    return jsonify({'slots': slots_data})


@app.route('/book/<int:test_id>/confirm', methods=['POST'])
def tester_confirm(test_id):
    test = Test.query.get_or_404(test_id)
    slot_id = request.form.get('slot_id', type=int)
    tester_name = request.form.get('tester_name', '').strip()
    tester_email = request.form.get('tester_email', '').strip()

    if not slot_id:
        flash('Please select a time slot.', 'danger')
        return redirect(url_for('tester_book', test_id=test_id))

    if not tester_name:
        flash('Please enter your name.', 'danger')
        return redirect(url_for('tester_book', test_id=test_id))

    slot = TimeSlot.query.get_or_404(slot_id)

    if slot.option.test_id != test_id:
        abort(400)

    if slot.is_booked:
        flash('This slot has already been booked. Please choose another.', 'warning')
        return redirect(url_for('tester_book', test_id=test_id))

    token = str(uuid.uuid4())
    slot.is_booked = True
    slot.tester_name = tester_name
    slot.tester_email = tester_email or None
    slot.booking_token = token
    slot.booked_at = datetime.utcnow()
    db.session.commit()

    return redirect(url_for('tester_success', token=token))


@app.route('/book/success/<token>')
def tester_success(token):
    slot = TimeSlot.query.filter_by(booking_token=token).first_or_404()
    option = slot.option
    test = option.test

    gcal_url = _build_gcal_url(slot, option, test)
    return render_template(
        'tester/confirm.html',
        slot=slot, option=option, test=test,
        gcal_url=gcal_url,
    )


def _build_gcal_url(slot, option, test):
    from urllib.parse import urlencode
    start_dt = datetime.combine(option.date, slot.start_time)
    end_dt = start_dt + timedelta(minutes=option.duration_minutes)

    params = {
        'action': 'TEMPLATE',
        'text': test.name,
        'dates': f"{start_dt.strftime('%Y%m%dT%H%M%S')}/{end_dt.strftime('%Y%m%dT%H%M%S')}",
        'location': (
            f"{test.location_name}, {test.street} {test.house_number}, "
            f"{test.postal_code} {test.city}, Room: {option.room}"
        ),
        'details': (
            f"Room: {option.room}\n"
            f"Google Maps: {test.google_maps_link}"
        ),
    }
    return 'https://www.google.com/calendar/render?' + urlencode(params)


@app.route('/book/download/<token>.ics')
def tester_download_ics(token):
    slot = TimeSlot.query.filter_by(booking_token=token).first_or_404()
    option = slot.option
    test = option.test

    cal = Calendar()
    cal.add('prodid', '-//Booking Tool//EN')
    cal.add('version', '2.0')
    cal.add('calscale', 'GREGORIAN')
    cal.add('method', 'PUBLISH')

    event = Event()
    event.add('summary', test.name)

    start_dt = datetime.combine(option.date, slot.start_time)
    end_dt = start_dt + timedelta(minutes=option.duration_minutes)
    event.add('dtstart', start_dt)
    event.add('dtend', end_dt)
    event.add('dtstamp', datetime.utcnow())

    location_str = (
        f"{test.location_name}, {test.street} {test.house_number}, "
        f"{test.postal_code} {test.city} – Room: {option.room}"
    )
    event.add('location', vText(location_str))

    description = (
        f"Test: {test.name}\n"
        f"Location: {test.location_name}\n"
        f"Address: {test.street} {test.house_number}, {test.postal_code} {test.city}\n"
        f"Room: {option.room}\n"
        f"Google Maps: {test.google_maps_link}\n"
        f"Duration: {option.duration_minutes} minutes"
    )
    event.add('description', vText(description))
    event.add('uid', f"{token}@bookingtool")

    cal.add_component(event)

    ics_data = cal.to_ical()
    buf = io.BytesIO(ics_data)
    buf.seek(0)

    safe_name = "".join(c if c.isalnum() or c in (' ', '-', '_') else '_' for c in test.name)
    filename = f"{safe_name}_{option.date.strftime('%Y-%m-%d')}.ics"

    return send_file(
        buf,
        mimetype='text/calendar',
        as_attachment=True,
        download_name=filename,
    )


# ---------------------------------------------------------------------------
# Root redirect
# ---------------------------------------------------------------------------

@app.route('/')
def index():
    return redirect(url_for('tester_index'))


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _get_own_test(test_id):
    test = Test.query.get_or_404(test_id)
    if test.admin_id != current_user.id:
        abort(403)
    return test


def _validate_test_form(name, location_name, street, house_number,
                         postal_code, city, google_maps_link):
    if not name:
        return 'Test name is required.'
    if not location_name:
        return 'Location name is required.'
    if not street:
        return 'Street is required.'
    if not house_number:
        return 'House number is required.'
    if not postal_code:
        return 'Postal code is required.'
    if not city:
        return 'City is required.'
    if not google_maps_link:
        return 'Google Maps link is required.'
    return None


# ---------------------------------------------------------------------------
# Context processors
# ---------------------------------------------------------------------------

@app.context_processor
def inject_now():
    return {'now': datetime.utcnow()}


# ---------------------------------------------------------------------------
# Init
# ---------------------------------------------------------------------------

with app.app_context():
    db.create_all()

if __name__ == '__main__':
    app.run(debug=True)
