# -*- coding: utf-8 -*-
"""自定义宠物接口：作者侧查状态/撤回/重提 + 管理员审核队列。
核心校验/状态机在 custom_pets.py，MCP 三工具共用同一份。
管理员走 require_perm('audit')（与现有审核队列同权限点）；
响应不带邮箱等敏感字段。"""
from flask import Blueprint, jsonify, request

import custom_pets
from auth import require_login, require_perm

bp = Blueprint('custom_pet', __name__)


def _result(out, ok_status=200):
    if isinstance(out, dict) and out.get('error') == 'not_found':
        return jsonify(out), 404
    if isinstance(out, dict) and 'error' in out:
        return jsonify(out), 400
    return jsonify(out), ok_status


@bp.route('/api/custom-pets', methods=['GET'])
@require_login
def my_custom_pets(user=None):
    return jsonify(custom_pets.list_own(user['id']))


@bp.route('/api/custom-pets', methods=['POST'])
@require_login
def submit_custom_pet(user=None):
    data = request.get_json(silent=True) or {}
    return _result(custom_pets.submit_package(
        user['id'], data.get('manifest'), data.get('sprites')), 201)


@bp.route('/api/custom-pets/listed', methods=['GET'])
@require_login
def listed_custom_pets(user=None):
    """已上架公开列表（非作者可见，字段对齐 Flutter 客户端解析）。"""
    return jsonify(custom_pets.list_listed(user['id']))


@bp.route('/api/custom-pets/<pet_id>', methods=['GET'])
@require_login
def my_custom_pet(pet_id, user=None):
    return _result(custom_pets.get_own(user['id'], pet_id))


@bp.route('/api/custom-pets/<pet_id>/withdraw', methods=['POST'])
@require_login
def withdraw_custom_pet(pet_id, user=None):
    return _result(custom_pets.withdraw(user['id'], pet_id))


@bp.route('/api/custom-pets/<pet_id>/resubmit', methods=['POST'])
@require_login
def resubmit_custom_pet(pet_id, user=None):
    data = request.get_json(silent=True) or {}
    manifest = data.get('manifest') or {}
    if not isinstance(manifest, dict):
        return jsonify({'error': 'manifest 须为对象'}), 400
    if manifest.get('id') != pet_id:
        return jsonify({'error': 'manifest.id 须与路径里的 id 一致'}), 400
    return _result(custom_pets.submit_package(
        user['id'], manifest, data.get('sprites')))


# ── 管理员审核 ──
@bp.route('/api/admin/custom-pets', methods=['GET'])
@require_perm('audit')
def admin_custom_pets(user):
    try:
        page = int(request.args.get('page') or 1)
        size = int(request.args.get('size') or 20)
    except ValueError:
        return jsonify({'error': 'page/size 须为整数'}), 400
    status = request.args.get('status') or 'pending_review'
    if status not in custom_pets.STATUSES:
        return jsonify({'error': 'status 不在审核状态里'}), 400
    return jsonify(custom_pets.admin_list(
        status, page, size, q=request.args.get('q') or ''))


@bp.route('/api/admin/custom-pets/<pet_id>', methods=['GET'])
@require_perm('audit')
def admin_custom_pet_detail(pet_id, user):
    return _result(custom_pets.admin_get(pet_id))


@bp.route('/api/admin/custom-pets/<pet_id>/approve', methods=['POST'])
@require_perm('audit')
def admin_custom_pet_approve(pet_id, user):
    data = request.get_json(silent=True) or {}
    price = data.get('final_price')
    if price is not None and (isinstance(price, bool)
                              or not isinstance(price, int)):
        return jsonify({'error': 'final_price 须为整数定档价'}), 400
    list_now = data.get('list_immediately', True)
    if not isinstance(list_now, bool):
        return jsonify({'error': 'list_immediately 须为布尔值'}), 400
    return _result(custom_pets.admin_review(
        user['id'], pet_id, 'approve', final_price=price,
        list_immediately=list_now))


@bp.route('/api/admin/custom-pets/<pet_id>/reject', methods=['POST'])
@require_perm('audit')
def admin_custom_pet_reject(pet_id, user):
    data = request.get_json(silent=True) or {}
    return _result(custom_pets.admin_review(
        user['id'], pet_id, 'reject', reason=data.get('reason') or ''))


@bp.route('/api/admin/custom-pets/<pet_id>/takedown', methods=['POST'])
@require_perm('audit')
def admin_custom_pet_takedown(pet_id, user):
    data = request.get_json(silent=True) or {}
    return _result(custom_pets.admin_review(
        user['id'], pet_id, 'takedown', reason=data.get('reason') or ''))


@bp.route('/api/admin/custom-pets/<pet_id>/list', methods=['POST'])
@require_perm('audit')
def admin_custom_pet_list(pet_id, user):
    return _result(custom_pets.admin_review(user['id'], pet_id, 'list'))
