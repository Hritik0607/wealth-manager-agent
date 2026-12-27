"""Data access and storage: database tables, external data sources and repositories.

This is the only package that knows about SQL or HTTP. The domain and engine never
import from here, so the maths can be tested without a database or the internet.
"""
