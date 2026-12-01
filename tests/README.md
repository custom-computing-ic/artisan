# Example-based tests

On Linux or macOS, create and activate the development environment as described in the
repository README, then install pytest and run:

```bash
python -m pip install pytest
python -m pytest tests
```

The tests copy example projects into temporary directories. Parsing requires
the configured Artisan environment, including libclang and compiler flags;
cloning also uses `clang-format`. Integration tests use `make` and the configured Conda compiler and
skip their respective checks if those commands are unavailable.
