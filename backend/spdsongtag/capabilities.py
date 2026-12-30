"""Read-only mount/policy capability probes; never attempt a write to music."""
import os
from .filesystem import SafetyError


def write_capability(cfg):
    configured=bool(cfg.write_enabled)
    available=False;read_only=None;directory_writable=False
    try:
        available=cfg.root.is_dir() and not cfg.root.is_symlink()
        if available:
            read_only=bool(os.statvfs(cfg.root).f_flag & os.ST_RDONLY)
            directory_writable=os.access(cfg.root,os.W_OK|os.X_OK,effective_ids=True)
    except (OSError,ValueError,NotImplementedError):pass
    if not configured:reason='write_disabled'
    elif not available or read_only is None:reason='library_unavailable'
    elif read_only:reason='library_read_only'
    elif not directory_writable:reason='library_permission_denied'
    else:reason='write_available'
    return {'configured':configured,'effective':reason=='write_available','available':available,
            'read_only_mount':read_only,'directory_writable':directory_writable,'reason':reason}


def write_status(cfg):
    capability=write_capability(cfg)
    return {'write_enabled':capability['effective'],'write_policy_enabled':capability['configured'],
            'write_capability':capability}


def require_write_root(cfg):
    capability=write_capability(cfg)
    if not capability['effective']:raise SafetyError(capability['reason'])


def require_writable_directory(fd):
    """Check actual directory descriptor immediately before any snapshot/temp."""
    try:
        if os.fstatvfs(fd).f_flag & os.ST_RDONLY:raise SafetyError('library_read_only')
        if not os.access('.',os.W_OK|os.X_OK,dir_fd=fd,effective_ids=True):raise SafetyError('library_permission_denied')
    except (OSError,NotImplementedError) as exc:raise SafetyError('library_unavailable') from exc
