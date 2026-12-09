"""Compatibility entry point for manager/admin operational sections."""

from dashboard.pages.operations import render_section


def render() -> None:
    """Render the manager overview."""
    render_section("Overview")
