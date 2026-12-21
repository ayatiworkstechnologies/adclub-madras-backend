from enum import StrEnum


class PermissionCode(StrEnum):
    """Permissions the code checks. Other portals add their own (e.g. `member.access`)."""

    ADMIN_ACCESS = "admin.access"
    CONTENT_VIEW = "content.view"
    CONTENT_EDIT = "content.edit"
    CONTENT_PUBLISH = "content.publish"
    MEDIA_VIEW = "media.view"
    MEDIA_UPLOAD = "media.upload"
    MEDIA_DELETE = "media.delete"
    JOBS_MANAGE = "jobs.manage"
    ENQUIRIES_VIEW = "enquiries.view"
    ENQUIRIES_MANAGE = "enquiries.manage"
    SETTINGS_MANAGE = "settings.manage"
    USERS_VIEW = "users.view"
    USERS_MANAGE = "users.manage"
    AUDIT_VIEW = "audit.view"


P = PermissionCode

PERMISSION_NAMES: dict[PermissionCode, str] = {
    P.ADMIN_ACCESS: "Access the admin CMS",
    P.CONTENT_VIEW: "View content and drafts",
    P.CONTENT_EDIT: "Create and edit drafts",
    P.CONTENT_PUBLISH: "Publish and unpublish content",
    P.MEDIA_VIEW: "View the media library",
    P.MEDIA_UPLOAD: "Upload and edit media",
    P.MEDIA_DELETE: "Delete media",
    P.JOBS_MANAGE: "Turn submitted jobs into listings, or reject them",
    P.ENQUIRIES_VIEW: "View public enquiries",
    P.ENQUIRIES_MANAGE: "Update public enquiries",
    P.SETTINGS_MANAGE: "Manage site settings",
    P.USERS_VIEW: "View users and roles",
    P.USERS_MANAGE: "Manage users and role assignments",
    P.AUDIT_VIEW: "View the audit log",
}

SUPER_ADMIN = "super_admin"

_EDITOR = {P.ADMIN_ACCESS, P.CONTENT_VIEW, P.CONTENT_EDIT, P.MEDIA_VIEW, P.MEDIA_UPLOAD}
_PUBLISHER = _EDITOR | {P.CONTENT_PUBLISH, P.MEDIA_DELETE, P.JOBS_MANAGE, P.ENQUIRIES_VIEW}

# code -> (name, description, permissions)
ROLE_DEFINITIONS: dict[str, tuple[str, str, set[PermissionCode]]] = {
    SUPER_ADMIN: ("Super Admin", "Full access, including users and roles.", set(P)),
    "admin": (
        "Admin",
        "Manages all content, settings and enquiries. Cannot change users.",
        set(P) - {P.USERS_MANAGE},
    ),
    "publisher": ("Publisher", "Edits and publishes content directly.", _PUBLISHER),
    "editor": ("Editor", "Creates and edits drafts. Cannot publish.", _EDITOR),
}
