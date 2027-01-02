# -*- coding: utf-8 -*-
"""AI 设置接口：模型选择 / 联网开关 / 额度 / 自带密钥（BYOK）。

密钥纪律：请求体里的明文只在本请求内加密落库；响应只回尾号；
错误信息不带密钥；本模块不打印任何密钥内容。
"""
from flask import Blueprint, request, jsonify

from auth import require_login
from ai_user_settings import (
    AI_MODELS, CAPABILITY_LABELS, CAPABILITY_LABELS_EN,
    get_ai_settings, model_by_id,
    quota_info, save_ai_settings, validate_byok_key,
)

bp = Blueprint('ai_settings', __name__)


def _settings_payload(user_id):
    s = get_ai_settings(user_id)
    models = []
    for m in AI_MODELS:
        models.append({
            'id': m['id'],
            'name': m['name'],
            'name_en': m.get('name_en', ''),
            'desc': m['desc'],
            'desc_en': m.get('desc_en', ''),
            'capabilities': m['capabilities'],
            'capability_labels': CAPABILITY_LABELS,
            'capability_labels_en': CAPABILITY_LABELS_EN,
        })
    return {
        'model_id': s['model_id'],
        'models': models,
        'web_search_enabled': s['web_search_enabled'],
        'quota': quota_info(user_id, s),
        'byok': {
            'configured': s['byok_configured'],
            'key_tail': s['byok_key_tail'],
            'enabled': s['byok_enabled'],
        },
    }


@bp.route('/api/ai/settings', methods=['GET'])
@require_login
def get_settings(user=None):
    return jsonify(_settings_payload(user['id']))


@bp.route('/api/ai/settings', methods=['PUT'])
@require_login
def put_settings(user=None):
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({'error': '请求格式不对，请刷新后重试'}), 400
    model_id = data.get('model_id')
    if model_id is not None and model_by_id(model_id) is None:
        return jsonify({'error': '这个模型现在不能选'}), 400
    web = data.get('web_search_enabled')
    byok_enabled = data.get('byok_enabled')
    for _v in (web, byok_enabled):
        if _v is not None and not isinstance(_v, bool):
            # 字符串 'false' 用 bool() 会变 True（关变开），只认真布尔
            return jsonify({'error': '请求格式不对，请刷新后重试'}), 400
    if byok_enabled:
        s = get_ai_settings(user['id'])
        if not s['byok_configured']:
            return jsonify({'error': '还没填自己的密钥，先填密钥再打开'}), 400
    save_ai_settings(
        user['id'],
        model_id=model_id,
        web_search_enabled=None if web is None else bool(web),
        byok_enabled=None if byok_enabled is None else bool(byok_enabled),
    )
    return jsonify(_settings_payload(user['id']))


@bp.route('/api/ai/settings/byok', methods=['PUT'])
@require_login
def put_byok(user=None):
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict) or not isinstance(data.get('api_key'), str):
        return jsonify({'error': '把密钥粘进来再保存'}), 400
    plain = data['api_key'].strip()
    if not plain:
        return jsonify({'error': '把密钥粘进来再保存'}), 400
    ok, err = validate_byok_key(plain)
    if not ok:
        return jsonify({'error': err}), 400
    try:
        save_ai_settings(user['id'], byok_plain_key=plain)
    except RuntimeError as e:
        return jsonify({'error': str(e)}), 503
    return jsonify(_settings_payload(user['id']))


@bp.route('/api/ai/settings/byok', methods=['DELETE'])
@require_login
def delete_byok(user=None):
    save_ai_settings(user['id'], clear_byok=True)
    return jsonify(_settings_payload(user['id']))
