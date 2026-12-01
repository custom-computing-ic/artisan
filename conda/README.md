# Building and publishing the Conda package

On Linux or macOS, create and activate the build environment from the repository root:

```bash
conda env create -f conda/environment.yml
conda activate conda-build
```

Authenticate with Anaconda (`anaconda login`), then build and upload the package:

```bash
bash conda/publish-conda-build.sh
```

The script builds one noarch package and uploads it using the currently
authenticated Anaconda account. Test it on each supported platform.

The package recipe is in `conda/recipe/`. To build and test without uploading:

```bash
bash conda/publish-conda-build.sh --build-only
```
