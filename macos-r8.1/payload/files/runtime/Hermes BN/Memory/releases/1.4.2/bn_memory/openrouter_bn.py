"""Explicit OpenRouter transport for Voyage 4 Large. No fallback or credentials in URLs."""
import hashlib
import json
import math
import os
from pathlib import Path
import stat
import urllib.request

MODEL = "mongodb/voyage-4-large"
URL = "https://openrouter.ai/api/v1/embeddings"
DIM = 1024


def secret(path):
    p = Path(path)
    fd = os.open(p, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as handle:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077 or info.st_size > 4096:
            raise PermissionError('private_embedding_key_required')
        value = handle.read().decode('ascii').strip()
    if not value or any(c.isspace() for c in value):
        raise ValueError('invalid_embedding_key')
    return value


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def validate(result, count):
    if not isinstance(result, dict) or result.get('error') or result.get('model') not in {MODEL, 'voyage-4-large'}:
        raise ValueError('unexpected_embedding_response')
    rows = result.get('data')
    if not isinstance(rows, list) or len(rows) != count:
        raise ValueError('embedding_batch_mismatch')
    ordered = [None] * count
    for row in rows:
        i, vector = row.get('index'), row.get('embedding')
        if type(i) != int or not 0 <= i < count or ordered[i] is not None:
            raise ValueError('embedding_index_mismatch')
        if (not isinstance(vector, list) or len(vector) != DIM or not any(vector)
                or any(type(x) not in (int, float) or not math.isfinite(x) for x in vector)):
            raise ValueError('embedding_vector_invalid')
        ordered[i] = row
    return dict(result, data=ordered)


def submit(texts, purpose, key_path, *, timeout=35):
    if not isinstance(texts, list) or not 1 <= len(texts) <= 64 or not all(isinstance(x, str) and x.strip() for x in texts):
        raise ValueError('embedding_input_invalid')
    if purpose not in (None, 'query', 'document'):
        raise ValueError('embedding_purpose_invalid')
    # Only send parameters advertised by this model. Query and document
    # intentionally use the same symmetric endpoint; cache keys remain distinct.
    body = {'model': MODEL, 'input': texts, 'encoding_format': 'float'}
    req = urllib.request.Request(URL, data=json.dumps(body, ensure_ascii=False).encode(),
        headers={'Authorization': 'Bearer ' + secret(key_path), 'Content-Type': 'application/json'})
    with urllib.request.build_opener(NoRedirect()).open(req, timeout=timeout) as response:
        if response.status != 200:
            raise RuntimeError('embedding_http_error')
        result = json.loads(response.read(12 * 1024 * 1024))
    return validate(result, len(texts))


def probe(key_path):
    result = submit(['Река и мост', 'Мост через реку', 'Телефонный тариф'], 'document', key_path)
    a,b,c = [r['embedding'] for r in result['data']]
    def cosine(x, y):
        dot = lambda w,v: math.fsum(t*u for t,u in zip(w,v))
        return dot(x,y) / math.sqrt(dot(x,x)*dot(y,y))
    near, far = cosine(a,b), cosine(a,c)
    if not near > far:
        raise RuntimeError('synthetic_nearest_neighbor_mismatch')
    return {'model': MODEL, 'dimensions': DIM, 'response_verified': True, 'ranking_example': True,
            'vectors': 3, 'tokens_reported': (result.get('usage') or {}).get('total_tokens')}


if __name__ == '__main__':
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument('--probe', type=Path, required=True)
    print(json.dumps(probe(parser.parse_args().probe)))
