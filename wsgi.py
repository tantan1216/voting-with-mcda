"""WSGI entry point for production servers such as Gunicorn on Render."""
from app import create_app

app = create_app()
