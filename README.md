# SCU Backend

API da Sociedade de Computação da UENF. Ela lê os arquivos Markdown do repositório
[scu-content](https://github.com/SCU-Sociedade-de-Computacao-da-UENF/scu-content), valida, converte para HTML e
entrega o conteúdo pronto para o front end. Não há banco de dados: o repositório é a fonte da verdade.

```
PR aprovado no scu-content → merge na main → webhook → backend baixa e valida → API atualizada
```

- Se a atualização falhar, a versão anterior continua no ar.
- Um arquivo inválido é ignorado sem afetar os outros. O motivo aparece em `/api/v1/status`.
- Se o webhook falhar, o conteúdo é verificado de novo quando chega uma requisição e já se passaram
  `CONTENT_REFRESH_SECONDS` (5 minutos por padrão).

## Como rodar

Com Docker:

```bash
docker compose up --build
```

Ou com Python 3.13:

```bash
python3.13 -m venv venv && source venv/bin/activate
pip install -r requirements-dev.txt
uvicorn app.main:app --reload
```

A documentação interativa fica em <http://localhost:8000/docs>.

Nenhuma variável é obrigatória para rodar localmente. Para mudar algo, copie `.env.example` para `.env`.
Rodando com Python, use `CONTENT_LOCAL_PATH=../scu-content` para testar conteúdo local antes do PR.
Nesse modo, as imagens apontam para o GitHub e não carregam até serem publicadas.

## Endpoints

| Método e rota | O que faz |
| --- | --- |
| `GET /api/v1/categories` | Categorias, com descrição e total de itens |
| `GET /api/v1/content` | Lista paginada. Filtros: `category`, `tag`, `q`, `page`, `page_size` |
| `GET /api/v1/content/{category}/{slug}` | Item completo: HTML, sumário, tempo de leitura e relacionados |
| `GET /api/v1/tags` | Tags em uso, das mais populares para as menos |
| `GET /api/v1/status` | Versão no ar e arquivos ignorados |
| `POST /api/v1/webhooks/github` | Recebe o aviso do GitHub |
| `GET /health` | Verificação de saúde |

Categorias: `alumni`, `tcc`, `research`, `scientific-initiation`, `roadmaps` e `events`.

O campo `html` já vem sanitizado. Os títulos têm `id`, que corresponde ao `id` de cada entrada em
`table_of_contents`.

## Deploy no Cloud Run

```bash
gcloud run deploy scu-backend --source . --region southamerica-east1 --allow-unauthenticated \
  --memory 512Mi --max-instances 2 \
  --set-env-vars 'CORS_ORIGINS=["https://SEU-FRONT-END"]' \
  --set-secrets 'GITHUB_WEBHOOK_SECRET=scu-webhook-secret:latest,GITHUB_TOKEN=scu-github-token:latest'
```

Antes, crie os dois segredos no Secret Manager e dê à conta de serviço acesso a eles. O `GITHUB_TOKEN` é opcional,
mas recomendado: sem ele, o GitHub limita a 60 requisições por hora por IP, e na nuvem o IP pode ser compartilhado.
Um token *fine-grained* com acesso somente leitura a repositórios públicos é suficiente.

O webhook atualiza apenas a instância que o recebe. Se houver mais de uma, as outras se atualizam na verificação
periódica.

## Configurar o webhook

No `scu-content`, em **Settings → Webhooks → Add webhook**:

- **Payload URL:** `https://SEU-BACKEND/api/v1/webhooks/github`
- **Content type:** `application/json`
- **Secret:** o mesmo valor de `GITHUB_WEBHOOK_SECRET` (gere com `openssl rand -hex 32`)
- **Eventos:** Just the push event

## Estrutura

```
app/
  api/                 rotas e webhook
  core/config.py       variáveis de ambiente
  content/
    models.py          campos aceitos em cada categoria
    parser.py          regras de validação
    markdown.py        Markdown → HTML seguro
    sources.py         leitura do GitHub ou de um diretório local
    store.py           conteúdo em memória, busca e atualização
    validate.py        validador usado nos PRs do scu-content
tests/
```

## Qualidade

```bash
ruff check . && ruff format --check . && pytest
python -m app.content.validate ../scu-content
```

Os PRs do `scu-content` são validados com o código da `main` deste repositório. Ao mudar um campo em
`models.py`, atualize também o modelo (`_template.md`) da categoria.
