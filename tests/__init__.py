"""Unit and consistency tests for the pipeline, its output and its crash behaviour.

    python -m pytest tests -q

They use no model weights and no personal data: frames are synthetic noise, faces are synthetic
boxes and embeddings are fixed vectors, so they run in a couple of seconds on any CPU.
"""
