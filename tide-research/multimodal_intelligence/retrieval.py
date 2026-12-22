"""Ephemeral authorized text-derived ranking for controlled document evidence.

Every materialization and ranking is tied to a current authorized read. No
persistent Chroma collection, global cache or native image embedding is used.
"""

from dataclasses import dataclass, field
from math import isfinite, hypot
import re

from model_runtime.contracts import Control, EmbeddingResult, Failure, FailureCode, ModelId, Operation
from model_runtime.providers.embedding import BGEAdapter
from .evidence import Reference, authorized_records
from .visual import validate_observation


@dataclass(frozen=True, slots=True)
class Candidate:
    reference: Reference
    representation: str
    text: str = field(repr=False)
    score: float


@dataclass(frozen=True, slots=True)
class FixtureEmbedding:
    """Static vectors for exact fixture text; no external callback or transport."""

    vectors: tuple[tuple[str, tuple[float, ...]], ...] = field(repr=False)

    def embed(self, text):
        return dict(self.vectors)[text]

    def embed_many(self, texts):
        return [self.embed(text) for text in texts]


def _words(text):
    return set(re.findall(r'[\w-]+',text.casefold()))


def rank(reader, principal, refs, question, control: Control, *, observations=(),
         embedding: BGEAdapter | None = None, qualified_model: ModelId | None = None,
         use_vector=False, top_k=3):
    if (not 1 <= top_k <= 10 or not 0 < len(refs) <= 16 or len(set(refs)) != len(refs)
            or type(question) is not str or not question.strip() or len(question.encode()) > 2048):
        return Failure(FailureCode.INVALID_INPUT)
    def current():
        return authorized_records(reader,principal,refs,checkpoint=control.remaining)
    try:
        records = current()
        candidates=[]
        visual = {obs.reference:obs for obs in observations}
        if len(visual)!=len(observations) or not set(visual)<=set(refs):
            return Failure(FailureCode.INVALID_INPUT)
        for record in records:
            control.remaining()
            if record.kind in {'text_block','table_cell'}:
                candidates.append((record.reference,'native_extracted_text',record.payload.decode('utf-8')))
            elif record.kind=='image' and record.reference in visual:
                obs=visual[record.reference]
                data=validate_observation(record, obs)
                text=' '.join([*(item['label'] for item in data['entities']),*(item['label'] for item in data['text']),
                               *(item['label'] for item in data['relationships'])])
                if text:
                    candidates.append((record.reference,'provisional_visual_description_text',text))
        if not candidates or sum(len(row[2].encode('utf-8')) for row in candidates)+len(question.encode()) > control.budget.input_bytes:
            return Failure(FailureCode.BUDGET if candidates else FailureCode.UNAVAILABLE)
        if use_vector:
            if (type(embedding) is not BGEAdapter or type(embedding.implementation) is not FixtureEmbedding
                    or embedding.count is not len or qualified_model is None or qualified_model.provider != 'fixture'
                    or embedding.config.identity!=qualified_model
                    or Operation.EMBED not in embedding.config.operations or control.budget.max_calls < 2):
                return Failure(FailureCode.UNSUPPORTED)
            if (sum(embedding.count(row[2]) for row in candidates) + embedding.count(question) > control.budget.input_tokens
                    or (len(candidates)+1)*embedding.config.embedding_dimensions*8 > control.budget.output_bytes):
                return Failure(FailureCode.BUDGET)
            current()
            docs=embedding.embed_documents(tuple(row[2] for row in candidates),control)
            if not isinstance(docs,EmbeddingResult) or docs.model!=qualified_model:
                return docs if isinstance(docs,Failure) else Failure(FailureCode.INVALID_RESPONSE)
            current()
            # The R4 counters are cumulative across both independent calls here.
            if docs.usage.input_tokens is None or docs.usage.input_tokens+embedding.count(question) > control.budget.input_tokens:
                return Failure(FailureCode.BUDGET)
            query=embedding.embed_query(question,control)
            if not isinstance(query,EmbeddingResult) or query.model!=qualified_model:
                return query if isinstance(query,Failure) else Failure(FailureCode.INVALID_RESPONSE)
            if query.usage.input_tokens is None or docs.usage.input_tokens+query.usage.input_tokens > control.budget.input_tokens:
                return Failure(FailureCode.BUDGET)
            if len(query.vectors)!=1 or len(docs.vectors)!=len(candidates):
                return Failure(FailureCode.INVALID_RESPONSE)
            def cosine(a,b):
                norm_a,norm_b=hypot(*a),hypot(*b)
                if not norm_a or not norm_b or not isfinite(norm_a) or not isfinite(norm_b):
                    raise ValueError('Invalid embedding norm')
                return sum((x/norm_a)*(y/norm_b) for x,y in zip(a,b,strict=True))
            weights=[cosine(vector,query.vectors[0]) for vector in docs.vectors]
            if not all(isfinite(weight) for weight in weights):
                return Failure(FailureCode.INVALID_RESPONSE)
        else:
            words=_words(question)
            weights=[float(len(words & _words(row[2]))) for row in candidates]
        current()
        control.remaining()
        ranked=sorted((Candidate(*row,score) for row,score in zip(candidates,weights)),
                      key=lambda item:(-item.score,item.reference.locator))
        return tuple(item for item in ranked[:top_k] if use_vector or item.score>0)
    except Exception as error:
        from model_runtime.contracts import InferenceError
        return Failure(error.code if isinstance(error,InferenceError) else FailureCode.UNAVAILABLE)
