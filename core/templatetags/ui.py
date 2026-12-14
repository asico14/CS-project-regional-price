from django import template

from core.text import format_som

register = template.Library()


@register.filter
def som(value):
    """{{ 12500|som }} -> "12 500"."""
    if value in (None, ""):
        return "—"
    return format_som(value)


@register.filter
def qty(value):
    """Basket quantity without useless zeros: Decimal("1.50") -> "1,5", Decimal("2.00") -> "2"."""
    text = format(value.normalize(), "f") if hasattr(value, "normalize") else str(value)
    return text.replace(".", ",")


@register.simple_tag(takes_context=True)
def query_with(context, **kwargs):
    """Current GET parameters with some replaced — keeps filters when paginating."""
    params = context["request"].GET.copy()
    for key, value in kwargs.items():
        params[key] = value
    return params.urlencode()
