"""Source-specific collectors.

Every collector here is bounded, read-only against its official endpoint, and
registered as ``research`` until its gates pass. Collectors must never write to
a source's state or promote evidence to an approved event.
"""
