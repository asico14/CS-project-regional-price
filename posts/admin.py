from django.contrib import admin

from .models import Post, PostComment, Rubric


@admin.register(Rubric)
class RubricAdmin(admin.ModelAdmin):
    list_display = ("name", "code", "hashtag", "order")
    list_editable = ("order",)


class PostCommentInline(admin.TabularInline):
    model = PostComment
    extra = 0
    readonly_fields = ("telegram_message_id", "author_name", "text", "created_at")


@admin.register(Post)
class PostAdmin(admin.ModelAdmin):
    list_display = ("id", "rubric", "status", "scheduled_at", "comments_enabled", "telegram_message_id", "language")
    list_filter = ("status", "rubric", "language", "comments_enabled")
    search_fields = ("text",)
    filter_horizontal = ("products", "stores", "cities")
    readonly_fields = ("telegram_message_id", "discussion_message_id", "published_at", "error_message", "created_by")
    inlines = [PostCommentInline]


@admin.register(PostComment)
class PostCommentAdmin(admin.ModelAdmin):
    list_display = ("post", "author_name", "text", "created_at")
    search_fields = ("text", "author_name")
