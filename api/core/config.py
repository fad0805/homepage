import os
from pathlib import Path

ENVIRONMENT = os.getenv('ENVIRONMENT')
SECRET_KEY = os.getenv('SECRET_KEY')
ALGORITHM = os.getenv('ALGORITHM', 'HS256')
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv('ACCESS_TOKEN_EXPIRE_MINUTES', 30))
REFRESH_TOKEN_EXPIRE_DAYS = int(os.getenv('REFRESH_TOKEN_EXPIRE_DAYS', 30))
# Keep auth cookies alive for as long as the refresh token is valid so that
# closing the browser does not end the session.
AUTH_COOKIE_MAX_AGE = REFRESH_TOKEN_EXPIRE_DAYS * 24 * 60 * 60
# After a refresh token is rotated, accept the previous one for a short window
# so concurrent requests do not invalidate each other's cookies.
REFRESH_TOKEN_GRACE_SECONDS = int(
    os.getenv('REFRESH_TOKEN_GRACE_SECONDS', 60)
)

# One-time gallery invite codes and the browser cookie they unlock. Access is
# hard-capped at one week, including sessions created before a config change.
GALLERY_COOKIE_NAME = os.getenv('GALLERY_COOKIE_NAME', 'gallery_access')
GALLERY_ACCESS_MAX_DAYS = 7
GALLERY_INVITE_MAX_HOURS = GALLERY_ACCESS_MAX_DAYS * 24
GALLERY_SESSION_DAYS = min(
    int(os.getenv('GALLERY_SESSION_DAYS', GALLERY_ACCESS_MAX_DAYS)),
    GALLERY_ACCESS_MAX_DAYS,
)
GALLERY_INVITE_HOURS = min(
    int(os.getenv('GALLERY_INVITE_HOURS', GALLERY_INVITE_MAX_HOURS)),
    GALLERY_INVITE_MAX_HOURS,
)
GALLERY_COOKIE_MAX_AGE = GALLERY_SESSION_DAYS * 24 * 60 * 60
# Revoked invite records older than this are removed automatically.
GALLERY_INVITE_RETENTION_DAYS = int(
    os.getenv('GALLERY_INVITE_RETENTION_DAYS', 30)
)

# S3-compatible object storage. Image columns store object keys; the public
# base URL below is applied when records are read.
S3_ENDPOINT_URL = os.getenv('S3_ENDPOINT_URL')
S3_REGION = os.getenv('S3_REGION') or 'ap-northeast-2'
S3_BUCKET = os.getenv('S3_BUCKET')
S3_ACCESS_KEY_ID = os.getenv('S3_ACCESS_KEY_ID')
S3_SECRET_ACCESS_KEY = os.getenv('S3_SECRET_ACCESS_KEY')
S3_PUBLIC_BASE_URL = os.getenv('S3_PUBLIC_BASE_URL')
S3_KEY_PREFIX = os.getenv('S3_KEY_PREFIX') or 'images'
S3_ADDRESSING_STYLE = os.getenv('S3_ADDRESSING_STYLE')
S3_ACL = os.getenv('S3_ACL')

# Background archive exports. Generated ZIPs are kept for a few days so the
# admin can download them after the job finishes.
ARCHIVE_DIR = Path(
    os.getenv('ARCHIVE_DIR', '/tmp/missing-island-archives')
)
ARCHIVE_RETENTION_HOURS = int(os.getenv('ARCHIVE_RETENTION_HOURS', 72))
# A newly created archive blocks another request from the same owner for this
# long. Set to 0 to allow immediate re-exports.
ARCHIVE_REEXPORT_HOURS = int(os.getenv('ARCHIVE_REEXPORT_HOURS', 24))
# A small delay between items keeps a large export from monopolizing the
# server. Set to 0 to disable throttling.
ARCHIVE_THROTTLE_SECONDS = float(os.getenv('ARCHIVE_THROTTLE_SECONDS', 0.05))

if ENVIRONMENT == 'development':
    import secrets
    SECRET_KEY = os.getenv('SECRET_KEY') or secrets.token_hex(32)
elif not SECRET_KEY:
    raise ValueError("SECRET_KEY environment variable is not set.")

# Web Push (browser notifications for routines and planner tasks). Generate a
# key pair once and keep it stable: changing the keys invalidates every
# existing browser subscription.
VAPID_PUBLIC_KEY = (os.getenv('VAPID_PUBLIC_KEY') or '').strip() or None
VAPID_PRIVATE_KEY = (
    (os.getenv('VAPID_PRIVATE_KEY') or '').strip() or None
)
VAPID_SUBJECT = (
    (os.getenv('VAPID_SUBJECT') or '').strip()
    or 'mailto:admin@example.com'
)

# Delivery rows exist so one alarm cannot be sent twice for the same local
# date, and so transient failures can be retried. They are not user-facing
# history, so old rows are pruned automatically.
REMINDER_DELIVERY_RETENTION_DAYS = max(
    1,
    int(os.getenv('REMINDER_DELIVERY_RETENTION_DAYS', 7)),
)

# Read-only external calendars shown inside the planner. Google Calendar and
# TickTick publish iCal feeds; Korean public holidays come from the KASI
# special-day API, which needs its own service key.
KASI_SERVICE_KEY = (os.getenv('KASI_SERVICE_KEY') or '').strip() or None
EXTERNAL_CALENDAR_TTL_SECONDS = max(
    60,
    int(os.getenv('EXTERNAL_CALENDAR_TTL_SECONDS', 900)),
)
HOLIDAY_CACHE_TTL_SECONDS = max(
    3600,
    int(os.getenv('HOLIDAY_CACHE_TTL_SECONDS', 86400)),
)

# TickTick Open API. Register an app at https://developer.ticktick.com and
# whitelist {SITE_URL}/api/planner/ticktick/callback as the redirect URI.
TICKTICK_CLIENT_ID = (os.getenv('TICKTICK_CLIENT_ID') or '').strip() or None
TICKTICK_CLIENT_SECRET = (
    os.getenv('TICKTICK_CLIENT_SECRET') or ''
).strip() or None
TICKTICK_REDIRECT_URI = (
    os.getenv('TICKTICK_REDIRECT_URI') or ''
).strip() or None
TICKTICK_SYNC_TTL_SECONDS = max(
    60,
    int(os.getenv('TICKTICK_SYNC_TTL_SECONDS', 600)),
)

# Security event logs are appended as daily JSON Lines files so no database
# schema changes are needed. Old daily files are removed automatically and
# high-severity events are sent to admin Web Push subscriptions.
SECURITY_LOG_DIR = Path(os.getenv('SECURITY_LOG_DIR', 'security-logs'))
SECURITY_LOG_RETENTION_DAYS = max(
    1,
    int(os.getenv('SECURITY_LOG_RETENTION_DAYS', 30)),
)
SECURITY_ALERT_COOLDOWN_SECONDS = max(
    0,
    int(os.getenv('SECURITY_ALERT_COOLDOWN_SECONDS', 60)),
)

# Interactive API documentation (Swagger UI / ReDoc / OpenAPI JSON) is useful
# in development but must not advertise every admin route elsewhere. Docs stay
# off unless this is explicit development mode or API_DOCS_ENABLED is true.
_docs_env = os.getenv('API_DOCS_ENABLED')
API_DOCS_ENABLED = (
    _docs_env.strip().lower() in ('1', 'true', 'yes', 'on')
    if _docs_env is not None
    else ENVIRONMENT == 'development'
)
