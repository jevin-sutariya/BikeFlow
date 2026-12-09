"""Compatibility entry point for the public station map."""

from dashboard.pages.stations import render_public_map


def render():
    render_public_map()
