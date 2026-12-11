def shop(request):
    """The cities for the header's city picker and the chosen one."""
    from catalog.shop import SESSION_CITY
    from locations.models import City

    if not getattr(request, "user", None) or not request.user.is_authenticated:
        return {}
    session = getattr(request, "session", None)
    return {
        "shop_cities": City.objects.all(),
        "shop_city": session.get(SESSION_CITY, "") if session is not None else "",
    }
