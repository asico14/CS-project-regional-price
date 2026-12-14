from django import template

from core.text import format_som

register = template.Library()


@register.filter
def som(value):
    """{{ 12500|som }} -> "12 500"."""
    if value in (None, ""):
        return "—"
    return format_som(value)


@register.simple_tag(takes_context=True)
def query_with(context, **kwargs):
    """Current GET parameters with some replaced — keeps filters when paginating."""
    params = context["request"].GET.copy()
    for key, value in kwargs.items():
        params[key] = value
    return params.urlencode()
