# 우체국금융개발원 채용공고 청킹 성능비교

`posid_test`와 `posid_test2`를 같은 질문으로 각각 검색하고, 각 검색 결과만으로 답변을 생성해 청킹 품질을 비교하는 로컬 서버입니다.

- A: `posid_test` / Semantic chunking
- B: `posid_test2` / Hierarchical chunking

## 과제 요건 대응표

| 과제 요구사항 | 구현 내용 | 구현 위치 | 충족 여부 |
| :---- | :---- | :---- | :---- |
| 본인 기관 양식과 유사한 10장 이내 문서 | 우체국금융개발원 채용공고 문서를 대상으로 질의응답 구성 | Supabase `posid_test`, `posid_test2` | 충족 |
| 청킹 기법 활용 | A는 Semantic chunking, B는 Hierarchical chunking으로 비교 | `TABLE_A`, `TABLE_B`, `CHUNKING_A`, `CHUNKING_B` | 충족 |
| Supabase Vector DB 적재 | Supabase에 적재된 두 vector table을 조회해 검색 수행 | `server.py`, `sql/setup_match_functions.sql` | 충족 |
| Chat Model OpenRouter 활용 | OpenRouter Chat Completions API로 `openai/gpt-5-mini` 호출 | `server.py`의 `call_openrouter_chat_completions()` | 충족 |
| Cohere Rerank 활용 | Advanced RAG에서 후보 청크를 Cohere `rerank-v3.5`로 재정렬 | `server.py`의 `cohere_rerank()` | 충족 |
| Naive RAG | vector similarity 기준 Top K 청크를 바로 컨텍스트로 사용 | UI `RAG Mode: Naive`, `run_candidate()` | 충족 |
| Advanced RAG | 후보 청크 검색 후 Cohere Rerank를 거쳐 Top K 컨텍스트 구성 | UI `RAG Mode: Advanced`, `cohere_rerank()` | 충족 |
| GitHub Repository 제출 | 소스 코드, README, SQL, 환경변수 템플릿을 repo 형태로 구성 | `.gitignore`, `.env.example`, README | 준비 완료 |

참고: 기본 검색 모드인 `RETRIEVAL_MODE=rest`는 Supabase 테이블에서 청크와 embedding을 가져와 서버에서 cosine similarity를 계산합니다. DB 내부 vector search 방식으로 제출하고 싶으면 `sql/setup_match_functions.sql`을 Supabase SQL Editor에서 실행한 뒤 `.env`의 `RETRIEVAL_MODE=rpc`로 변경하면 됩니다.

## 구현 방식

이 프로젝트는 Naive RAG와 Advanced RAG를 선택해서 비교할 수 있는 도구입니다.

1. 사용자 질문을 OpenAI embedding 모델로 임베딩합니다.
2. Supabase의 `posid_test`, `posid_test2` 테이블에서 청크와 임베딩을 가져옵니다.
3. Naive RAG는 vector similarity 기준으로 각 테이블별 Top K 청크를 고릅니다.
4. Advanced RAG는 더 많은 후보 청크를 가져온 뒤 Cohere Rerank로 재정렬합니다.
5. 각 테이블의 검색 결과만 컨텍스트로 사용해 OpenRouter의 `openai/gpt-5-mini`가 답변합니다.
6. 두 답변, 유사도 또는 rerank 점수, 응답 시간, 근거 청크를 화면에서 나란히 비교합니다.

기본 검색 모드는 `RETRIEVAL_MODE=rest`라서 Supabase RPC 함수 없이 실행됩니다. `sql/setup_match_functions.sql`은 DB 내부 검색을 쓰고 싶을 때만 필요합니다.

## 실행 순서

1. `.env.example`을 `.env`로 복사한 뒤 값을 채웁니다.
2. 서버를 실행합니다.

```bash
cp .env.example .env
python3 server.py
```

브라우저에서 `http://127.0.0.1:8787`을 엽니다.

## 필요한 값

- `OPENAI_API_KEY`
- `OPENROUTER_API_KEY`
- `COHERE_API_KEY`
- `SUPABASE_URL`
- `SUPABASE_SERVICE_ROLE_KEY`

Supabase RLS와 RPC 권한을 직접 열어 둔 경우에는 `SUPABASE_ANON_KEY`도 쓸 수 있지만, 로컬 비교 도구에서는 `SUPABASE_SERVICE_ROLE_KEY`가 가장 단순합니다.

중요: `.env`는 GitHub에 올리면 안 됩니다. 이 저장소는 `.gitignore`에서 `.env`를 제외합니다.

## 기본 모델

- Chat: `openai/gpt-5-mini` via OpenRouter
- Embedding: `text-embedding-3-small`
- Rerank: `rerank-v3.5` via Cohere

다른 정확한 모델 slug를 쓰려면 `.env`에서 `OPENROUTER_MODEL`, `OPENAI_EMBEDDING_MODEL`, `COHERE_RERANK_MODEL`을 바꾸면 됩니다.

## 테이블 전제

두 테이블은 아래 컬럼을 가진다고 가정합니다.

- `id bigint`
- `content text`
- `metadata jsonb`
- `embedding vector(1536)`

임베딩 차원이 다르면 `sql/setup_match_functions.sql`의 `vector(1536)` 값을 테이블 차원에 맞게 바꿔야 합니다.

## GitHub 제출

GitHub에는 소스 코드만 올립니다. API 키가 들어 있는 `.env`는 커밋하지 않습니다.

```bash
git init
git add server.py public sql README.md .env.example .gitignore
git commit -m "Add RAG chunking comparison app"
git branch -M main
git remote add origin https://github.com/<YOUR_ID>/<YOUR_REPO>.git
git push -u origin main
```

업로드 전 확인:

```bash
git status --short --ignored
```

`!! .env`처럼 ignored로 보여야 정상입니다. `A .env`로 보이면 커밋하면 안 됩니다.

## 배포 참고

이 앱은 OpenAI와 Supabase 키를 서버에서 사용하므로 GitHub Pages 같은 정적 호스팅만으로는 실행할 수 없습니다.

온라인 데모 URL이 필요하면 Render, Railway, Fly.io 같은 Python 서버 호스팅을 사용합니다. 배포 환경 변수에는 아래 값을 등록합니다.

- `OPENAI_API_KEY`
- `OPENROUTER_API_KEY`
- `COHERE_API_KEY`
- `SUPABASE_URL`
- `SUPABASE_SERVICE_ROLE_KEY`
- `HOST=0.0.0.0`
- `PORT`: 배포 플랫폼이 제공하는 값을 사용

로컬 실행만 제출해도 되는 과제라면 GitHub repo와 README 실행 방법만으로 충분합니다.
