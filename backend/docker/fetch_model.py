"""Downloads the default embedding model into one directory. Runs while the image is built."""

import shutil
import sys
from pathlib import Path

from fastembed import TextEmbedding

from verity.config import EMBEDDING_DIMENSIONS, Settings

target = Path(sys.argv[1])
name = Settings.model_fields["embedding_model"].default
embedding = TextEmbedding(name, cache_dir="model-cache")
# The download directory holds links into a cache. Copying follows them.
shutil.copytree(embedding.model._model_dir, target)

copy = TextEmbedding(name, specific_model_path=str(target))
assert len(next(iter(copy.embed(["test"])))) == EMBEDDING_DIMENSIONS
