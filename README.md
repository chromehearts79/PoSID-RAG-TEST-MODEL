# 우체국금융개발원 채용공고 RAG 구현

`posid_test`와 `posid_test2`를 같은 질문으로 각각 검색하고, 각 검색 결과만으로 답변을 생성해 RAG 기반 질의응답과 청킹 품질을 비교하는 로컬 서버입니다.

- A: `posid_test` / Semantic chunking
- B: `posid_test2` / Hierarchical chunking

## 실행 화면

![RAG chunking comparison app screenshot](docs/rag-compare-screenshot.png)

## 비교 구조

이 프로젝트는 두 가지 비교 축을 분리해서 구현합니다.

1. **청킹 방식 비교**
   - A는 `posid_test` 테이블을 사용하며 Semantic chunking 결과입니다.
   - B는 `posid_test2` 테이블을 사용하며 Hierarchical chunking 결과입니다.
   - 같은 질문을 A/B 두 테이블에 각각 검색해 어떤 청킹 방식이 더 좋은 근거와 답변을 만드는지 비교합니다.

2. **RAG 방식 선택**
   - 화면의 `RAG Mode`에서 `Naive` 또는 `Advanced`를 선택합니다.
   - `Naive`는 vector similarity 기준 Top K 청크를 바로 컨텍스트로 사용합니다.
   - `Advanced`는 vector similarity로 더 많은 후보 청크를 먼저 가져온 뒤, Cohere Rerank로 재정렬해서 최종 Top K 컨텍스트를 구성합니다.

즉, A/B는 `Naive RAG`와 `Advanced RAG`를 뜻하는 것이 아닙니다. A/B는 청킹 방식 비교이고, `Naive`/`Advanced`는 두 테이블 모두에 동일하게 적용되는 RAG 처리 방식입니다.

예를 들어 `RAG Mode: Naive`를 선택하면 `Semantic chunking + Naive RAG`와 `Hierarchical chunking + Naive RAG`를 비교합니다. `RAG Mode: Advanced`를 선택하면 `Semantic chunking + Advanced RAG`와 `Hierarchical chunking + Advanced RAG`를 비교합니다.

## 청킹 방식 설명

이 프로젝트는 같은 우체국금융개발원 채용공고 문서를 두 가지 방식으로 청킹해 Supabase Vector DB에 적재한 뒤, 동일한 질문에 대한 검색 결과와 답변 품질을 비교합니다.

| 구분 | 테이블 | 청킹 방식 | 설명 | 기대 효과 |
| :---- | :---- | :---- | :---- | :---- |
| A | `posid_test` | Semantic chunking | 문장의 의미 흐름과 내용 단위가 끊기지 않도록 유사한 의미 단락을 중심으로 청크를 구성한 방식입니다. | 질문 의도와 의미적으로 가까운 근거 문장을 찾는 데 유리합니다. |
| B | `posid_test2` | Hierarchical chunking | 채용공고의 제목, 항목, 세부 조건처럼 문서 안의 계층 구조를 기준으로 상위 맥락과 하위 내용을 함께 보존하도록 청크를 구성한 방식입니다. | 채용 분야, 지원 자격, 전형 절차처럼 문서 구조가 중요한 질문에 유리합니다. |

비교 기준은 단순히 답변 문장만 보는 것이 아니라, 검색된 청크의 유사도 점수, 근거 청크 내용, 답변의 구체성, 질문과 근거의 일치도를 함께 확인하는 방식입니다. 따라서 이 앱은 "어떤 청킹 방식이 더 좋은 답을 만드는가"를 같은 질문 조건에서 비교하기 위한 실험 도구입니다.

## 원천 문서와 적재 스크립트

원천 문서와 Supabase 업로드 과정을 repo 안에서 확인할 수 있도록 포함했습니다.

- 원천 문서: `docs/source/posid_recruitment_notice.md`
- 청킹/업로드 스크립트: `scripts/chunk_and_upload.py`
- Supabase SQL: `sql/setup_match_functions.sql`

Supabase SQL Editor에서 `sql/setup_match_functions.sql`을 실행하면 `posid_test`, `posid_test2` 테이블과 `match_posid_test`, `match_posid_test2` 검색 함수가 준비됩니다.

스크립트는 기본적으로 Supabase에 쓰지 않는 dry-run으로 동작합니다.

```bash
python3 scripts/chunk_and_upload.py --mode both
```

Supabase 테이블을 새로 적재해야 할 때만 `.env` 값을 채운 뒤 `--upload`을 붙입니다.

```bash
python3 scripts/chunk_and_upload.py --mode both --upload
```

기존 행을 지우고 다시 적재하려면 `--reset`을 함께 사용합니다.

```bash
python3 scripts/chunk_and_upload.py --mode both --upload --reset
```

주의: `--reset`은 `TABLE_A`, `TABLE_B`에 지정된 테이블의 기존 행을 삭제한 뒤 다시 업로드합니다. 제출 검증용으로는 먼저 dry-run 결과를 확인하는 것이 안전합니다.

## 과제 요건 대응표

| 과제 요구사항 | 구현 내용 | 구현 위치 | 충족 여부 |
| :---- | :---- | :---- | :---- |
| 본인 기관 양식과 유사한 10장 이내 문서 | 우체국금융개발원 채용공고 문서를 대상으로 질의응답 구성 | `docs/source/posid_recruitment_notice.md` | 충족 |
| 청킹 기법 활용 | A는 Semantic chunking, B는 Hierarchical chunking으로 비교 | `scripts/chunk_and_upload.py`, `CHUNKING_A`, `CHUNKING_B` | 충족 |
| Supabase Vector DB 적재 | Supabase에 적재된 두 vector table을 조회하고, SQL 파일로 테이블/검색 함수 구성을 제공 | `server.py`, `scripts/chunk_and_upload.py`, `sql/setup_match_functions.sql` | 충족 |
| Chat Model OpenRouter 활용 | OpenRouter Chat Completions API로 `openai/gpt-5-mini` 호출 | `server.py`의 `call_openrouter_chat_completions()` | 충족 |
| Cohere Rerank 활용 | Advanced RAG에서 후보 청크를 Cohere `rerank-v3.5`로 재정렬 | `server.py`의 `cohere_rerank()` | 충족 |
| Naive RAG | vector similarity 기준 Top K 청크를 바로 컨텍스트로 사용 | UI `RAG Mode: Naive`, `run_candidate()` | 충족 |
| Advanced RAG | 후보 청크 검색 후 Cohere Rerank를 거쳐 Top K 컨텍스트 구성 | UI `RAG Mode: Advanced`, `cohere_rerank()` | 충족 |
| GitHub Repository 제출 | 소스 코드, README, SQL, 환경변수 템플릿을 repo 형태로 구성 | `.gitignore`, `.env.example`, README | 준비 완료 |

참고: 기본 검색 모드인 `RETRIEVAL_MODE=auto`는 Supabase RPC 함수가 있으면 DB 내부 pgvector 검색을 먼저 사용하고, RPC가 실패하면 서버에서 cosine similarity를 계산하는 REST fallback으로 동작합니다. DB 내부 vector search만 강제하려면 `RETRIEVAL_MODE=rpc`, fallback 없이 서버 계산만 쓰려면 `RETRIEVAL_MODE=rest`로 변경하면 됩니다.

## 구현 방식

이 프로젝트는 Naive RAG와 Advanced RAG를 선택해서 비교할 수 있는 도구입니다.

1. 사용자 질문을 OpenAI embedding 모델로 임베딩합니다.
2. Supabase의 `posid_test`, `posid_test2` 테이블에서 청크와 임베딩을 가져옵니다.
3. Naive RAG는 vector similarity 기준으로 각 테이블별 Top K 청크를 고릅니다.
4. Advanced RAG는 더 많은 후보 청크를 가져온 뒤 Cohere Rerank로 재정렬합니다.
5. 각 테이블의 검색 결과만 컨텍스트로 사용해 OpenRouter의 `openai/gpt-5-mini`가 답변합니다.
6. 두 답변, 유사도 또는 rerank 점수, 응답 시간, 근거 청크를 화면에서 나란히 비교합니다.

원천 문서를 다시 적재해야 하는 경우 `scripts/chunk_and_upload.py`가 문서를 Semantic/Hierarchical 방식으로 나누고, OpenAI embedding을 생성한 뒤 `posid_test`, `posid_test2`에 업로드합니다.

기본 검색 모드는 `RETRIEVAL_MODE=auto`입니다. `sql/setup_match_functions.sql`을 실행해 둔 경우 Supabase RPC 기반 pgvector 검색을 우선 사용하고, RPC 함수가 없으면 REST 방식으로 자동 대체됩니다.

## 실행 순서

1. `.env.example`을 `.env`로 복사한 뒤 값을 채웁니다.
2. Supabase SQL Editor에서 `sql/setup_match_functions.sql`을 실행합니다.
3. 필요하면 `scripts/chunk_and_upload.py`로 원천 문서를 청킹해 Supabase에 업로드합니다.
4. 서버를 실행합니다.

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

## 제출 전 체크리스트

- `docs/source/posid_recruitment_notice.md`로 원천 문서를 확인할 수 있습니다.
- `scripts/chunk_and_upload.py --mode both`로 청킹 결과를 dry-run 확인할 수 있습니다.
- `sql/setup_match_functions.sql`로 Supabase 테이블과 match 함수를 재구성할 수 있습니다.
- `RAG Mode: Naive`와 `RAG Mode: Advanced`를 화면에서 선택해 같은 질문을 비교할 수 있습니다.
- `.env`는 `.gitignore`에 포함되어 API 키가 GitHub에 올라가지 않습니다.

## GitHub 제출

GitHub에는 소스 코드만 올립니다. API 키가 들어 있는 `.env`는 커밋하지 않습니다.

```bash
git init
git add server.py public sql docs scripts README.md .env.example .gitignore render.yaml requirements.txt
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

## 선택 사항: 온라인 배포

과제 제출은 GitHub repository 주소와 README 실행 방법만으로 충분합니다. 아래 내용은 별도의 온라인 데모 URL이 필요한 경우에만 참고합니다.

이 앱은 OpenAI와 Supabase 키를 서버에서 사용하므로 GitHub Pages 같은 정적 호스팅만으로는 실행할 수 없습니다.

온라인 데모 URL이 필요하면 Render, Railway, Fly.io 같은 Python 서버 호스팅을 사용합니다. 가장 단순한 방법은 Render Web Service로 배포하는 것입니다.

### Render 배포 순서

1. 이 프로젝트를 GitHub repository에 push합니다.
2. Render에서 `New > Web Service`를 선택하고 GitHub repository를 연결합니다.
3. 설정값을 아래처럼 입력합니다.

| 항목 | 값 |
| :---- | :---- |
| Runtime | Python |
| Build Command | `pip install -r requirements.txt` |
| Start Command | `python3 server.py` |

4. 환경변수를 등록합니다. 값이 비어 있으면 앱은 뜨지만 실제 질문 처리에서 오류가 납니다.

- `OPENAI_API_KEY`
- `OPENROUTER_API_KEY`
- `COHERE_API_KEY`
- `SUPABASE_URL`
- `SUPABASE_SERVICE_ROLE_KEY`
- `HOST=0.0.0.0`
- `CHAT_PROVIDER=openrouter`
- `OPENROUTER_MODEL=openai/gpt-5-mini`
- `OPENAI_EMBEDDING_MODEL=text-embedding-3-small`
- `COHERE_RERANK_MODEL=rerank-v3.5`
- `RETRIEVAL_MODE=auto`
- `TABLE_A=posid_test`
- `TABLE_B=posid_test2`
- `CHUNKING_A=Semantic`
- `CHUNKING_B=Hierarchical`

`PORT`는 Render가 자동으로 제공합니다. 직접 고정값을 넣지 않습니다.

5. 배포가 완료되면 Render가 `https://...onrender.com` 형식의 URL을 발급합니다. 온라인 시연이 필요한 경우에만 이 URL을 추가로 공유합니다.

이 저장소에는 `render.yaml`도 포함되어 있어 Render Blueprint 방식으로도 배포할 수 있습니다. `sync: false`로 표시된 API 키들은 Render 화면에서 직접 입력해야 하며, GitHub에 올라가지 않습니다.

주의: 온라인 URL은 공개되므로 접속한 사람이 질문을 실행하면 OpenAI, OpenRouter, Cohere API 사용량이 발생할 수 있습니다. 제출 후 장기간 공개할 필요가 없으면 Render 서비스를 일시 중지하는 것이 안전합니다.

현재 과제 안내 기준으로는 GitHub repository 주소 제출이 핵심이며, 배포 URL은 필수 제출물이 아닙니다.
