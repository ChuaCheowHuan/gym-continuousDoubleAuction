"""The frozen evaluator: the one scorer every candidate is judged by (plan §5, §8, §9).

The improvement loop may read its scores but never edit it. Its files are hashed in
FROZEN.sha256 and `freeze.verify()` runs before every scoring.
"""
