from django import template

from core.permissions import can_open

register = template.Library()


@register.filter
def may_open(user, url):
    """{% if user|may_open:"/admin/transport/vehicle/" %}: show a link only to people it works for."""
    return can_open(user, url)
