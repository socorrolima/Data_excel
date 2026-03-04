# 📊 EXCEL DATA AGENT

> Plataforma inteligente de análise de planilhas Excel via linguagem natural.  
> Converse com seus dados. Sem código. Sem SQL.

---

## 🚀 Início Rápido

### 1. Pré-requisitos
- Python 3.10+
- pip

### 2. Instalar dependências

```bash
pip install -r requirements.txt
```

### 3. Executar o servidor

```bash
# Na raiz do projeto (pasta excel-data-agent/)
uvicorn backend.main:app --reload --host 0.0.0.0 --port 8000
```

### 4. Acessar

| Página | URL |
|--------|-----|
| Landing Page | http://localhost:8000 |
| Chat Interface | http://localhost:8000/chat |
| API Docs | http://localhost:8000/api/docs |

---

## 🧠 Modo IA Avançado (Opcional)

Para interpretação semântica via Claude/Anthropic:

```bash
export ANTHROPIC_API_KEY="sua-chave-aqui"
uvicorn backend.main:app --reload
```

Sem a chave, o sistema usa o motor local de regex (funciona para a maioria das perguntas).

---

## 📁 Estrutura do Projeto

```
excel-data-agent/
│
├── backend/
│   ├── __init__.py
│   ├── main.py           # FastAPI: rotas REST, upload, query, export
│   ├── database.py       # SQLAlchemy async: engine, sessões, init_db
│   ├── models.py         # ORM: Spreadsheet, QueryHistory
│   ├── excel_service.py  # Leitura Excel, cache DataFrame, metadados
│   ├── ai_agent.py       # Interpretação NLP: regex + Anthropic API
│   ├── query_engine.py   # Executores pandas: COUNT, MEAN, FILTER...
│   └── chart_generator.py# Geração de configs Chart.js
│
├── frontend/
│   ├── index.html        # Landing page
│   └── chat.html         # Interface principal de chat
│
├── uploads/              # Arquivos .xlsx enviados pelos usuários
├── results/              # CSVs exportados
├── requirements.txt
└── README.md
```

---

## 💬 Exemplos de Perguntas

### Contagem
```
quantas linhas existem na planilha?
quantas famílias possuem renda abaixo de 500?
quantos registros têm sexo igual a "feminino"?
```

### Estatísticas
```
qual a média da coluna renda?
qual o valor máximo de renda?
estatísticas completas da planilha
```

### Filtros
```
mostre registros com renda menor que 300
listar famílias do bairro "Centro"
registros com nome contendo "Silva"
```

### Agrupamentos
```
quantas famílias existem por bairro?
distribuição por sexo
média de renda por bairro
```

### Ordenação
```
top 10 maiores rendas
ordenar por renda crescente
qual o bairro com mais registros?
```

### Gráficos
```
crie um gráfico de renda por bairro
gráfico de pizza por sexo
histograma de distribuição de renda
```

### Exploração
```
quais são as colunas disponíveis?
valores únicos da coluna bairro
mostrar primeiros 20 registros
```

---

## 🔌 API REST

### Upload
```http
POST /api/upload
Content-Type: multipart/form-data

file: <arquivo.xlsx>
```

### Consulta
```http
POST /api/spreadsheets/{id}/query
Content-Type: application/json

{
  "question": "quantas famílias têm renda abaixo de 500?",
  "sheet_name": "Sheet1",
  "use_ai": true
}
```

### Listar Planilhas
```http
GET /api/spreadsheets
```

### Histórico
```http
GET /api/spreadsheets/{id}/history?limit=50
```

### Exportar CSV
```http
GET /api/spreadsheets/{id}/export
GET /api/spreadsheets/{id}/export?query_id=42
```

---

## ⚙️ Configuração

| Variável de Ambiente | Padrão | Descrição |
|---------------------|--------|-----------|
| `ANTHROPIC_API_KEY` | `` | Chave API Anthropic (opcional) |
| `PORT` | `8000` | Porta do servidor |

---

## 🛡️ Segurança

- ✅ Validação de extensões: `.xlsx`, `.xls`, `.xlsm` apenas
- ✅ Limite de tamanho: 50MB por arquivo
- ✅ Sem execução de código arbitrário (pandas apenas)
- ✅ Nomes de arquivo com UUID para evitar colisões
- ✅ SQLAlchemy ORM (proteção contra SQL injection)
- ✅ CORS configurável

---

## 🏗️ Arquitetura

```
Usuario
  │
  ▼
Frontend (HTML/JS/Chart.js)
  │ HTTP REST
  ▼
FastAPI (main.py)
  │
  ├── Upload → excel_service.py → Pandas DataFrame Cache
  │
  └── Query → ai_agent.py → query_engine.py → DataFrame
                │                   │
                ▼                   ▼
          NLP (regex /         Executores
          Anthropic API)       (COUNT, MEAN,
                               FILTER, GROUPBY...)
                                    │
                                    ▼
                            chart_generator.py
                                    │
                                    ▼
                            Resposta JSON
                         (texto + tabela + gráfico)
```

---

## 📦 Tecnologias

| Camada | Tecnologia |
|--------|-----------|
| Backend | Python 3.10+, FastAPI |
| ORM | SQLAlchemy 2.0 (async) |
| Banco | SQLite (aiosqlite) |
| Dados | Pandas, NumPy |
| IA Local | Regex + NLP rules |
| IA Cloud | Anthropic Claude API |
| Frontend | HTML5, CSS3, Vanilla JS |
| Gráficos | Chart.js 4 |
| Fontes | Syne, JetBrains Mono, Inter |

---

*Excel Data Agent — v1.0.0*
