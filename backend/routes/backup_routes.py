# -*- coding: utf-8 -*-
"""整库备份一键恢复接口（2026-12-27）：预览 → 确认执行 → 快照下载。

只恢复到当前登录账号；未登录 401。执行必须带 confirm=1 与冲突策略，
恢复前自动快照（见 backup_restore.py 安全口径）。
"""
from flask import Blueprint, jsonify, request, send_file

from auth import require_login
from backup_restore import (RestoreError, execute_restore, list_snapshots,
                            parse_package, preview, snapshot_path)

bp = Blueprint('backup', __name__)


def _read_package():
    f = request.files.get('file')
    if not f or not (f.filename or '').strip():
        raise RestoreError('请先选择备份 zip 文件')
    if not f.filename.strip().lower().endswith('.zip'):
        raise RestoreError('整库恢复要选导出的备份 zip')
    f.stream.seek(0)
    return parse_package(f.stream.read())


@bp.route('/api/backup/restore/preview', methods=['POST'])
@require_login
def restore_preview(user=None):
    try:
        pkg = _read_package()
        return jsonify(preview(user['id'], pkg))
    except RestoreError as e:
        return jsonify({'error': str(e)}), 400
    except Exception as e:
        print('[ERROR]', e)
        return jsonify({'error': '预览失败，请稍后再试'}), 500


@bp.route('/api/backup/restore', methods=['POST'])
@require_login
def restore_execute(user=None):
    if (request.form.get('confirm') or '') != '1':
        return jsonify({'error': '还没确认恢复后果，先看预览再确认'}), 400
    strategy = (request.form.get('strategy') or 'skip').strip()
    try:
        pkg = _read_package()
        return jsonify(execute_restore(user['id'], pkg, strategy))
    except RestoreError as e:
        return jsonify({'error': str(e)}), 400
    except Exception as e:
        print('[ERROR]', e)
        return jsonify({'error': '恢复失败，当前数据没被改动（快照已留），稍后再试'}), 500


@bp.route('/api/backup/snapshots', methods=['GET'])
@require_login
def snapshots(user=None):
    return jsonify({'items': list_snapshots(user['id'])})


@bp.route('/api/backup/snapshots/<name>', methods=['GET'])
@require_login
def snapshot_download(name, user=None):
    path = snapshot_path(user['id'], name)
    if not path:
        return jsonify({'error': '这份快照不存在'}), 404
    return send_file(path, mimetype='application/zip', as_attachment=True,
                     download_name='知屿恢复前快照-' + name)
