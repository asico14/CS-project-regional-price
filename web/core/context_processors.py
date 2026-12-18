def shop(request):
    """The cities for the header's city picker and the chosen one."""
    from catalog.shop import SESSION_CITY
    from locations.models import City

    if not getattr(request, "user", None) or not request.user.is_authenticated:
        return {}
    session = getattr(request, "session", None)
    match = getattr(request, "resolver_match", None)
    name = getattr(match, "url_name", "") or ""
    namespace = getattr(match, "namespace", "") or ""
    if name == "index":
        active = "home"
    elif name == "promotion_list":
        active = "promotions"
    elif name == "price_entry":
        active = "prices"
    else:
        active = {"catalog": "products", "locations": "stores", "baskets": "baskets",
                  "posts": "posts"}.get(namespace, "")
    return {
        "nav_active": active,
        "public_site_url": __import__("os").environ.get("SITE_URL", "").strip(),
        "shop_cities": City.objects.all(),
        "shop_city": session.get(SESSION_CITY, "") if session is not None else "",
    }
