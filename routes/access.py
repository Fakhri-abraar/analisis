from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify
from flask_login import login_required, current_user
from extensions import db
from models import User, File
from models.access import UserAccess
from models.file_access_request import FileAccessRequest
from datetime import datetime

access_bp = Blueprint('access', __name__, url_prefix='/access')

@access_bp.route('/settings', methods=['GET', 'POST'])
@login_required
def settings():
    if request.method == 'POST':
        # Logika untuk mengubah status privat/publik
        is_private = request.form.get('is_private') == 'true'
        current_user.is_private = is_private
        db.session.commit()
        flash('Profile settings updated!', 'success')
        return redirect(url_for('access.settings'))

    # Ambil daftar pengguna yang telah Anda beri izin
    authorized_list = db.session.query(
        User.username
    ).join(
        UserAccess, User.id == UserAccess.authorized_user_id
    ).filter(
        UserAccess.owner_id == current_user.id
    ).all()
    
    # Render template baru yang akan kita buat nanti
    return render_template('access_settings.html', authorized_list=authorized_list)

@access_bp.route('/toggle-privacy', methods=['POST'])
@login_required
def toggle_privacy():
    """Toggle user privacy status between public and private"""
    current_user.is_private = not current_user.is_private
    db.session.commit()
    status = "Private" if current_user.is_private else "Public"
    flash(f'Your account is now {status}!', 'success')
    return redirect(url_for('main.dashboard'))

@access_bp.route('/grant', methods=['POST'])
@login_required
def grant_access():
    username = request.form.get('username')
    recipient = User.query.filter_by(username=username).first()

    if not recipient:
        flash(f'User "{username}" not found.', 'error')
        return redirect(url_for('access.settings'))
    
    if recipient.id == current_user.id:
        flash('You cannot grant access to yourself.', 'error')
        return redirect(url_for('access.settings'))

    # Cek apakah sudah ada
    existing_access = UserAccess.query.filter_by(
        owner_id=current_user.id,
        authorized_user_id=recipient.id
    ).first()
    
    if existing_access:
        flash(f'You have already granted access to {username}.', 'info')
        return redirect(url_for('access.settings'))

    # Buat izin baru
    new_access = UserAccess(
        owner_id=current_user.id,
        authorized_user_id=recipient.id
    )
    db.session.add(new_access)
    db.session.commit()
    flash(f'Access granted to {username}!', 'success')
    return redirect(url_for('access.settings'))

@access_bp.route('/request/<int:file_id>', methods=['POST'])
@login_required
def request_file_access(file_id):
    """Request access to a specific file"""
    file = File.query.get_or_404(file_id)
    
    # Can't request access to your own file
    if file.owner_id == current_user.id:
        return jsonify({'success': False, 'message': 'Cannot request access to your own file'}), 400
    
    # Check if already requested
    existing_request = FileAccessRequest.query.filter_by(
        requester_id=current_user.id,
        owner_id=file.owner_id,
        file_id=file_id,
        status='pending'
    ).first()
    
    if existing_request:
        return jsonify({'success': False, 'message': 'You have already requested access to this file'}), 400
    
    # Check if already approved
    approved_request = FileAccessRequest.query.filter_by(
        requester_id=current_user.id,
        owner_id=file.owner_id,
        file_id=file_id,
        status='approved'
    ).first()
    
    if approved_request:
        return jsonify({'success': False, 'message': 'You already have access to this file'}), 400
    
    # Create new request
    new_request = FileAccessRequest(
        requester_id=current_user.id,
        owner_id=file.owner_id,
        file_id=file_id
    )
    db.session.add(new_request)
    db.session.commit()
    
    return jsonify({'success': True, 'message': 'Access request sent successfully'})

@access_bp.route('/request-user/<int:user_id>', methods=['POST'])
@login_required
def request_user_access(user_id):
    """Request access to all files of a user"""
    owner = User.query.get_or_404(user_id)
    
    # Can't request access to yourself
    if owner.id == current_user.id:
        return jsonify({'success': False, 'message': 'Cannot request access to your own files'}), 400
    
    # Check if already requested (file_id=None means all user files)
    existing_request = FileAccessRequest.query.filter_by(
        requester_id=current_user.id,
        owner_id=user_id,
        file_id=None,
        status='pending'
    ).first()
    
    if existing_request:
        return jsonify({'success': False, 'message': 'You have already requested access to this user\'s files'}), 400
    
    # Create new request
    new_request = FileAccessRequest(
        requester_id=current_user.id,
        owner_id=user_id,
        file_id=None  # None means all files
    )
    db.session.add(new_request)
    db.session.commit()
    
    return jsonify({'success': True, 'message': 'Access request sent successfully'})

@access_bp.route('/respond-request/<int:request_id>/<string:action>', methods=['POST'])
@login_required
def respond_to_access_request(request_id, action):
    """Approve or deny an access request"""
    access_request = FileAccessRequest.query.get_or_404(request_id)
    
    # Only the owner can respond
    if access_request.owner_id != current_user.id:
        flash('You do not have permission to respond to this request.', 'error')
        return redirect(url_for('connections.notifications_page'))
    
    if action == 'approve':
        access_request.status = 'approved'
        access_request.responded_at = datetime.utcnow()
        
        # Grant access in UserAccess table
        if access_request.file_id:
            # Specific file access - you might want to track this differently
            # For now, grant general access to the requester
            pass
        
        # Create UserAccess entry so they can view files
        existing_access = UserAccess.query.filter_by(
            owner_id=current_user.id,
            authorized_user_id=access_request.requester_id
        ).first()
        
        if not existing_access:
            new_access = UserAccess(
                owner_id=current_user.id,
                authorized_user_id=access_request.requester_id
            )
            db.session.add(new_access)
        
        db.session.commit()
        flash(f'Access granted to {access_request.requester.username}!', 'success')
    
    elif action == 'deny':
        access_request.status = 'denied'
        access_request.responded_at = datetime.utcnow()
        db.session.commit()
        flash(f'Access request from {access_request.requester.username} denied.', 'info')
    
    return redirect(url_for('connections.notifications_page'))

@access_bp.route('/revoke/<int:access_id>', methods=['POST'])
@login_required
def revoke_access(access_id):
    """Revoke access granted to a user"""
    access = UserAccess.query.get_or_404(access_id)
    
    # Only the owner can revoke
    if access.owner_id != current_user.id:
        flash('You do not have permission to revoke this access.', 'error')
        return redirect(url_for('connections.notifications_page'))
    
    authorized_user = User.query.get(access.authorized_user_id)
    db.session.delete(access)
    
    # Also update any approved FileAccessRequest records back to denied/revoked
    file_requests = FileAccessRequest.query.filter_by(
        requester_id=access.authorized_user_id,
        owner_id=current_user.id,
        status='approved'
    ).all()
    
    for req in file_requests:
        req.status = 'revoked'
        req.responded_at = datetime.utcnow()
    
    db.session.commit()
    flash(f'Access revoked from {authorized_user.username}.', 'success')
    return redirect(url_for('connections.notifications_page'))