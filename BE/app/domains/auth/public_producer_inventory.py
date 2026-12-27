"""SEC-04 S6a explicit HTTP producer and delivery inventory.

Default-off precursor. When the new registry principal is selected, only
S5 query admission and non-corpus health/authentication endpoints continue.
All derived/data routes remain shut until their isolated store and publication
boundary are independently approved. Unknown endpoints and changed routes
are denied by default. Authentication-protected and legacy flag-off routes
are not changed. This is not the S6b outermost transport gate.
"""
from __future__ import annotations

# Each reviewed rule is keyed on endpoint, route pattern, and explicit method.
# A new route, renamed view, alias or method requires an inventory review.
GROUPS = {
    'CONTROL': (
        ('ready', '/ready', 'GET'),
        ('home', '/', 'GET'),
        ('health', '/health', 'GET'),
    ),
    'AUTHENTICATION': (
        ('auth_register', '/auth/register', 'POST'),
        ('auth_login', '/auth/login', 'POST'),
        ('auth_password_reset', '/auth/password-reset', 'POST'),
        ('auth_logout', '/auth/logout', 'POST'),
        ('auth_logout_all', '/auth/logout-all', 'POST'),
        ('auth_refresh', '/auth/refresh', 'POST'),
        ('auth_me', '/auth/me', 'GET'),
    ),
    'OTHER': (
        ('stats', '/stats', 'GET'),
        ('api_vision_status', '/api/vision/status', 'GET'),
        ('api_config_status', '/api/config/status', 'GET'),
        ('api_vision_transcribe', '/api/vision/transcribe', 'POST'),
        ('static', '/static/<path:filename>', 'GET'),
    ),
    'JOB_DELIVERY': (
        ('job_timeline', '/jobs/<job_id>/timeline', 'GET'),
        ('api_job_get', '/api/jobs/<job_id>', 'GET'),
        ('api_job_cancel', '/api/jobs/<job_id>/cancel', 'POST'),
        ('query_status', '/query-status/<job_id>', 'GET'),
        ('query_resume', '/query-resume/<job_id>', 'POST'),
        ('query_stream', '/query-stream/<job_id>', 'GET'),
    ),
    'ACCOUNT_USAGE': (
        ('usage_me', '/usage/me', 'GET'),
        ('usage_me_events', '/usage/me/events', 'GET'),
        ('usage_me_breakdown', '/usage/me/breakdown', 'GET'),
        ('billing_capability', '/billing/capability', 'GET'),
    ),
    'CATALOG_OR_MUTATION': (
        ('upload_file', '/upload-file', 'POST'),
        ('upload', '/upload', 'POST'),
        ('get_source_status', '/sources/<source_id>/status', 'GET'),
        ('upload_multiple', '/upload-multiple', 'POST'),
        ('api_documents_upload', '/api/documents/upload', 'POST'),
        ('api_documents_list', '/api/documents', 'GET'),
        ('api_documents_get', '/api/documents/<document_id>', 'GET'),
        ('api_documents_delete', '/api/documents/<document_id>', 'DELETE'),
        ('api_library', '/api/library', 'GET'),
        ('api_documents_patch', '/api/documents/<document_id>', 'PATCH'),
        ('api_documents_opened', '/api/documents/<document_id>/opened', 'POST'),
        ('api_collections_list', '/api/collections', 'GET'),
        ('api_collections_create', '/api/collections', 'POST'),
        ('api_collections_patch', '/api/collections/<collection_id>', 'PATCH'),
        ('api_collections_delete', '/api/collections/<collection_id>', 'DELETE'),
        ('api_documents_bulk', '/api/documents/bulk', 'POST'),
        ('api_document_questions', '/api/documents/<document_id>/questions', 'GET'),
        ('api_documents_sections', '/api/documents/<document_id>/sections', 'GET'),
        ('api_documents_chunks', '/api/documents/<document_id>/chunks', 'GET'),
        ('api_documents_file', '/api/documents/<document_id>/file', 'GET'),
        ('list_indexed', '/list-indexed', 'GET'),
        ('delete_source', '/delete-source', 'POST'),
        ('delete_source_v2', '/sources/<source_id>', 'DELETE'),
    ),
    'CHUNK_OR_KEYWORD': (
        ('api_search', '/api/search', 'POST'),
        ('api_document_search', '/api/documents/<document_id>/search', 'POST'),
        ('get_chunk_text', '/chunk-text/<int:chunk_id>', 'GET'),
    ),
    'MINDMAP': (
        ('api_study_maps_generate', '/api/study-maps/generate', 'POST'),
        ('api_study_maps_job', '/api/study-maps/jobs/<job_id>', 'GET'),
        ('api_study_maps_job_cancel', '/api/study-maps/jobs/<job_id>/cancel', 'POST'),
        ('api_study_maps_get', '/api/study-maps/<map_id>', 'GET'),
        ('api_document_study_maps', '/api/documents/<document_id>/study-maps', 'GET'),
        ('mindmap_capability', '/mindmaps/capability', 'GET'),
        ('suggest_mindmap_topics', '/mindmaps/suggest-topics', 'POST'),
        ('generate_mindmap', '/generate-mindmap', 'POST'),
        ('mindmap_status', '/mindmap-status/<job_id>', 'GET'),
        ('mindmap_cancel', '/mindmap-cancel/<job_id>', 'POST'),
        ('get_mindmap_node_context', '/mindmaps/<mindmap_id>/nodes/<node_id>/context', 'GET'),
        ('list_mindmaps', '/mindmaps', 'GET'),
        ('update_mindmap', '/mindmaps/<mindmap_id>', 'PUT'),
        ('patch_mindmap_appearance', '/mindmaps/<mindmap_id>/appearance', 'PATCH'),
        ('delete_mindmap', '/mindmaps/<string:mindmap_id>', 'DELETE'),
        ('create_mindmap_export', '/mindmaps/<mindmap_id>/exports', 'POST'),
        ('get_mindmap_export', '/mindmaps/exports/<job_id>', 'GET'),
        ('cancel_mindmap_export', '/mindmaps/exports/<job_id>/cancel', 'POST'),
        ('download_mindmap_export', '/mindmaps/exports/<job_id>/download', 'GET'),
    ),
    'LEARNING_OR_ACCOUNT': (
        ('api_document_quizzes', '/api/documents/<document_id>/quizzes', 'GET'),
        ('api_quizzes_generate', '/api/quizzes/generate', 'POST'),
        ('api_quizzes_job', '/api/quizzes/jobs/<job_id>', 'GET'),
        ('api_quizzes_job_cancel', '/api/quizzes/jobs/<job_id>/cancel', 'POST'),
        ('api_quizzes_get', '/api/quizzes/<quiz_id>', 'GET'),
        ('api_quizzes_validation_logs', '/api/quizzes/jobs/<job_id>/validation-logs', 'GET'),
        ('api_attempt_open', '/api/quizzes/<quiz_id>/attempts', 'POST'),
        ('api_attempt_get', '/api/attempts/<attempt_id>', 'GET'),
        ('api_attempt_save_answers', '/api/attempts/<attempt_id>/answers', 'PATCH'),
        ('api_attempt_submit', '/api/attempts/<attempt_id>/submit', 'POST'),
        ('api_attempt_regrade', '/api/attempts/<attempt_id>/regrade', 'POST'),
        ('api_attempt_grading_job', '/api/attempts/jobs/<job_id>', 'GET'),
        ('api_attempt_results', '/api/quizzes/results/<attempt_id>', 'GET'),
        ('api_quiz_attempts', '/api/quizzes/<quiz_id>/attempts', 'GET'),
        ('api_attempt_masteries', '/api/attempts/<attempt_id>/concept-masteries', 'GET'),
        ('api_review_plan_generate', '/api/review-plans/generate', 'POST'),
        ('api_review_plan_by_attempt', '/api/review-plans/<attempt_id>', 'GET'),
        ('api_review_plan_items', '/api/review-plans/<review_plan_id>/items', 'GET'),
        ('api_practice_generate', '/api/practice/generate', 'POST'),
        ('api_practice_get', '/api/practice/<practice_quiz_id>', 'GET'),
        ('api_practice_regrade', '/api/practice/<practice_quiz_id>/regrade', 'POST'),
        ('api_practice_submit', '/api/practice/<practice_quiz_id>/submit', 'POST'),
        ('api_practice_comparison', '/api/practice/<practice_quiz_id>/comparison', 'GET'),
        ('api_review_queue', '/api/review/queue', 'GET'),
        ('api_review_calendar', '/api/review/calendar', 'GET'),
        ('api_review_item_reviewed', '/api/review/items/<item_id>/reviewed', 'POST'),
        ('api_review_item_reschedule', '/api/review/items/<item_id>/reschedule', 'POST'),
        ('api_progress_weekly', '/api/progress/weekly', 'GET'),
        ('api_activity_recent', '/api/activity/recent', 'GET'),
        ('api_me_preferences', '/api/me/preferences', 'GET'),
        ('api_me_preferences_update', '/api/me/preferences', 'PUT'),
        ('api_notifications', '/api/notifications', 'GET'),
        ('api_notifications_unread_count', '/api/notifications/unread-count', 'GET'),
        ('api_notification_read', '/api/notifications/<notification_id>/read', 'POST'),
        ('api_notifications_read_all', '/api/notifications/read-all', 'POST'),
        ('api_progress_overview', '/api/progress/overview', 'GET'),
        ('api_progress_concepts', '/api/progress/concepts', 'GET'),
        ('api_progress_attempts', '/api/progress/attempts', 'GET'),
    ),
    'S5_ADMISSION': (
        ('query', '/query', 'POST'),
    ),
    'CONVERSATION': (
        ('clear_conversation_context', '/conversations/<conversation_id>/clear-context', 'POST'),
        ('delete_conversation', '/conversations/<conversation_id>', 'DELETE'),
        ('get_conversation_messages', '/conversations/<conversation_id>/messages', 'GET'),
    ),
    'SUMMARY': (
        ('generate_summary', '/generate-summary', 'POST'),
        ('summary_status', '/summary-status/<job_id>', 'GET'),
        ('summary_cancel', '/summary-cancel/<job_id>', 'POST'),
        ('summaries_options', '/summaries', 'OPTIONS'),
        ('list_summaries', '/summaries', 'GET'),
        ('delete_summary', '/summaries/<string:summary_id>', 'DELETE'),
    ),
    'MEMORY_TREE': (
        ('memory_tree_status', '/memory-tree-status', 'GET'),
        ('get_memory_tree', '/memory-tree/<source_stem>', 'GET'),
    ),
}

ALLOWED_GROUPS = frozenset({"CONTROL", "AUTHENTICATION", "S5_ADMISSION"})
ROUTE_GROUP = {rule: group for group, rules in GROUPS.items() for rule in rules}


def public_route_allowed(endpoint: str | None, rule: str | None, method: str, *,
                         automatic_options: bool = False, implicit_head: bool = False) -> bool:
    """No corpus data or results may leave through an unreviewed HTTP surface."""
    if method == "HEAD" and implicit_head:
        method = "GET"
    if method == "OPTIONS" and automatic_options:
        # Flask's auto-preflight for the same reviewed route does not run the
        # producer. Explicit OPTIONS for blocked routes is still unavailable.
        return any(
            ep == endpoint and path == rule and group in ALLOWED_GROUPS
            for (ep, path, _), group in ROUTE_GROUP.items()
        )
    return ROUTE_GROUP.get((endpoint, rule, method)) in ALLOWED_GROUPS
