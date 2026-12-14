from django.contrib.auth.mixins import LoginRequiredMixin, UserPassesTestMixin


class StaffRequiredMixin(LoginRequiredMixin, UserPassesTestMixin):
    """Only logged-in staff users (the operator) may use the custom pages."""

    def test_func(self):
        return self.request.user.is_staff
