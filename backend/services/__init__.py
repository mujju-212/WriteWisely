"""Services package with lazy re-exports to prevent circular imports during startup."""

from importlib import import_module

_LAZY_EXPORTS = {
    "call_llm": ("services.llm_service", "call_llm"),
    "call_llm_chat": ("services.llm_service", "call_llm_chat"),
    "check_text": ("services.checker_service", "check_text"),
    "generate_otp": ("services.email_service", "generate_otp"),
    "save_otp": ("services.email_service", "save_otp"),
    "verify_otp": ("services.email_service", "verify_otp"),
    "send_otp_email": ("services.email_service", "send_otp_email"),
    "save_errors": ("services.pattern_service", "save_errors"),
    "get_error_summary": ("services.pattern_service", "get_error_summary"),
    "get_top_errors": ("services.pattern_service", "get_top_errors"),
    "add_credits": ("services.pattern_service", "add_credits"),
    "update_streak": ("services.pattern_service", "update_streak"),
    "get_badges": ("services.pattern_service", "get_badges"),
    "CREDIT_VALUES": ("services.pattern_service", "CREDIT_VALUES"),
    "BADGES": ("services.pattern_service", "BADGES"),
}

__all__ = list(_LAZY_EXPORTS.keys())


def __getattr__(name: str):
    if name in _LAZY_EXPORTS:
        module_name, attr_name = _LAZY_EXPORTS[name]
        module = import_module(module_name)
        value = getattr(module, attr_name)
        globals()[name] = value
        return value
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
