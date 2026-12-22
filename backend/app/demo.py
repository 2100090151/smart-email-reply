"""Sample data for demo mode. The business and people are invented."""

DOCUMENT_TITLE = "Services and policies (sample)"
DOCUMENT = """Website packages
A business website with up to 5 pages costs Rs 25,000. It includes a contact form, mobile layout and basic SEO setup. Delivery takes 2 to 3 weeks after the content is received.

Online store
An online store costs Rs 60,000 and includes product pages, a payment gateway and an order dashboard. Delivery takes 5 to 6 weeks.

Payment terms
Projects start after a 40 percent advance payment. The remaining 60 percent is due before the site goes live. Payment is accepted by UPI or bank transfer.

Support
Free support covers bug fixes for 30 days after launch. After that, a maintenance plan costs Rs 2,000 per month and includes updates, backups and small text changes.

Refund policy
The advance payment is refundable within 7 days if design work has not started. Once design work has started, the advance is not refundable.

Working hours
The team is available Monday to Saturday, 10 am to 7 pm IST. Meetings can be booked on Google Meet or by phone.
"""

# name, address, subject, body, hours ago, automated reason
EMAILS = [
    ("Kavya Menon", "kavya@example.com", "Website cost for my bakery",
     "Hello,\n\nI run a small bakery and need a website with about 5 pages. How much does it cost, and how long is the delivery?\n\nThanks,\nKavya", 1, ""),
    ("Arjun Rao", "arjun@example.com", "Refund of advance",
     "Hi,\n\nI paid the advance payment four days ago but my plans have changed. Is the advance refundable? Design work has not started yet as far as I know.\n\nArjun", 3, ""),
    ("Meera Shah", "meera@example.com", "Do you build iPhone apps?",
     "Hi team,\n\nDo you also develop native iPhone apps? We need one with barcode scanning by March. Please share a quote.\n\nMeera", 5, ""),
    ("Daniel", "daniel@example.com", "Thank you!",
     "Got the files, all good. Thanks for the quick help!", 7, ""),
    ("Cloud Weekly", "newsletter@example.com", "This week in cloud", "Top stories this week. Unsubscribe any time.", 9, "Newsletter or mailing list"),
]
