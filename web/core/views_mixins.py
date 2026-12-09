"""Small reusable pieces for the create/edit views of all apps."""

from django.contrib import messages
from django.urls import reverse


class FormPageMixin:
    """Fills the context of ``core/object_form.html`` and shows a message.

    Set on the view: ``cancel_url_name`` and four translatable texts, where
    ``%(object)s`` is replaced by the object, e.g.
    ``title_edit = _("Edit store: %(object)s")``.
    """

    template_name = "core/object_form.html"
    cancel_url_name = None
    title_new = ""
    title_edit = ""
    message_created = ""
    message_saved = ""

    def get_cancel_url(self):
        return reverse(self.cancel_url_name)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        editing = getattr(self, "object", None) is not None and self.object.pk
        context["form_title"] = (
            self.title_edit % {"object": self.object} if editing else self.title_new
        )
        context["cancel_url"] = self.get_cancel_url()
        return context

    def form_valid(self, form):
        created = form.instance.pk is None
        response = super().form_valid(form)
        text = self.message_created if created else self.message_saved
        messages.success(self.request, text % {"object": self.object})
        return response
