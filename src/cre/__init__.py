"""Scriptology Clinical Rules Engine (CRE), phase 1: STARS measures.

Deterministic rules engine driven by a versioned rule library (rules/*.yaml) and a profile
(profiles/*.yaml). Claude is used only for authoring and note text (cre.llm); no patient is
included, excluded or ranked by a language model.
"""
__version__ = "0.1.0"
