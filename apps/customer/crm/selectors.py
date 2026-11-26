"""Read-side selectors for CRM lead lifecycle services."""

from apps.crm.models import Lead, Opportunity
from apps.customer.models import Contact, Customer


def active_lead_queryset():
    return Lead.objects.filter(deleted_at__isnull=True)


def active_customer_queryset():
    return Customer.objects.filter(delete_time=0)


def customer_contact_queryset(customer):
    return Contact.objects.filter(customer=customer)


def lead_conversion_opportunity(lead):
    """Return the opportunity already produced for a converted lead, if any."""
    return Opportunity.objects.filter(
        source_lead=lead,
        deleted_at__isnull=True,
    ).order_by('id').first()
