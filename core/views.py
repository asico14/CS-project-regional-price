from datetime import timedelta

from django.conf import settings
from django.utils import timezone
from django.views.generic import TemplateView

from catalog.models import Price, Product, Store
from catalog.services import weekly_price_alerts
from posts.models import Post

from .mixins import StaffRequiredMixin


class DashboardView(StaffRequiredMixin, TemplateView):
    template_name = "core/dashboard.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        today = timezone.localdate()
        week_start = today - timedelta(days=today.weekday())  # Monday of this week
        context.update(
            product_count=Product.objects.count(),
            store_count=Store.objects.filter(is_active=True).count(),
            prices_this_week=Price.objects.filter(recorded_at__date__gte=week_start).count(),
            week_start=week_start,
            upcoming_posts=Post.objects.filter(status=Post.Status.SCHEDULED)
            .select_related("rubric")
            .order_by("scheduled_at")[:10],
            failed_posts=Post.objects.filter(status=Post.Status.FAILED)
            .select_related("rubric")
            .order_by("-updated_at")[:10],
            price_alerts=weekly_price_alerts(settings.PRICE_ALERT_THRESHOLD_PERCENT)[:15],
            alert_threshold=settings.PRICE_ALERT_THRESHOLD_PERCENT,
        )
        return context
