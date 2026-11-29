# Backend — Sistema de Controle de Atendimento

API responsável pelo gerenciamento de filas e atendimentos de um laboratório de análises clínicas. O backend foi desenvolvido em **Python**, utilizando **FastAPI** e **MySQL 8.0**.

O sistema atende às operações do totem de retirada de senhas, do terminal dos atendentes, do painel de chamadas e da área administrativa do gestor.

## Tecnologias

- **Python 3.12+**
- **FastAPI** — criação da API REST
- **MySQL 8.0** — banco de dados principal
- **SQLAlchemy** — integração com o banco de dados
- **Alembic** — gerenciamento de migrações
- **JWT** — autenticação e autorização
- **WebSocket** — atualização em tempo real do painel
- **Pytest** — testes automatizados
- **Ruff** — análise e padronização do código
- **Mypy** — verificação de tipos

## Funcionalidades

- Geração e gerenciamento de senhas dos tipos **SP**, **SG** e **SE**.
- Controle das filas de atendimento e chamada do próximo cliente.
- Associação de atendentes a guichês.
- Registro de chamadas, início e encerramento de atendimentos.
- Registro de não comparecimento e nova chamada.
- Autenticação e controle de acesso por perfil.
- Administração de atendentes, guichês e parâmetros do sistema.
- Consulta de relatórios e indicadores.
- Atualização do painel por WebSocket, com mecanismo alternativo de consulta periódica.
- Registro de eventos para auditoria e acompanhamento operacional.

## Requisitos

- Python 3.12 ou superior.
- MySQL 8.0.
- Git.
- PowerShell no Windows ou terminal Bash no Linux/macOS.

## Configuração do ambiente

As instruções abaixo consideram que o backend está dentro da pasta `backend/` do repositório principal.

### 1. Clonar o repositório

```bash
git clone URL_DO_REPOSITORIO
cd NOME_DO_REPOSITORIO
```

### 2. Configurar as variáveis de ambiente

Na raiz do projeto, copie o arquivo `.env.example` para `.env` e ajuste as configurações necessárias, principalmente a conexão com o banco de dados e a chave de segurança.

Exemplo de configuração:

```dotenv
DATABASE_URL=mysql+pymysql://USUARIO:SENHA@localhost:3306/NOME_DO_BANCO
SECRET_KEY=SUBSTITUA_POR_UMA_CHAVE_FORTE
```

Use os nomes e formatos definidos no `.env.example` do projeto. Não publique o arquivo `.env` nem credenciais reais no GitHub.

### 3. Preparar o ambiente

O repositório disponibiliza scripts de configuração na pasta `scripts/`.

**Windows (PowerShell):**

```powershell
.\scripts\setup.ps1 -StartLocalDb
```

**Linux/macOS:**

```bash
chmod +x scripts/*.sh
./scripts/setup.sh
```

O processo de configuração prepara o ambiente virtual, instala as dependências e executa as etapas de banco de dados previstas pelo projeto.

## Executar a API

Com o ambiente configurado, execute o script de inicialização do backend a partir da raiz do repositório.

**Windows (PowerShell):**

```powershell
.\scripts\run-backend.ps1
```

A API fica disponível, por padrão, em:

- API: http://localhost:8000
- Documentação interativa (Swagger): http://localhost:8000/docs
- Documentação alternativa (ReDoc): http://localhost:8000/redoc
- Verificação de saúde: http://localhost:8000/health
- Verificação de prontidão: http://localhost:8000/ready
- Métricas Prometheus: http://localhost:8000/metrics

## Banco de dados e migrações

O banco principal utilizado pelo projeto é o **MySQL 8.0**. As migrações são gerenciadas pelo Alembic e fazem parte do processo de configuração do repositório.

Configure a variável `DATABASE_URL` no `.env` de acordo com o ambiente utilizado. Para testes de concorrência, o projeto também permite configurar `TEST_MYSQL_URL` apontando para um banco MySQL descartável.

## Autenticação e segurança

A API utiliza autenticação baseada em JWT e controle de permissões por perfil de usuário.

Cuidados importantes:

- Defina uma `SECRET_KEY` longa, aleatória e exclusiva em ambientes reais.
- Não envie arquivos `.env`, senhas ou tokens para o repositório.
- Utilize HTTPS em produção.
- Restrinja as origens permitidas na configuração de CORS.
- Altere as credenciais de demonstração antes de qualquer implantação.

As credenciais criadas pelo seed são destinadas ao ambiente de demonstração/desenvolvimento:

| Perfil | Usuário | Senha |
|---|---|---|
| Gestor | `gestor` | `Gestor@123` |
| Atendente | `atendente` | `Atendente@123` |

## Regras gerais de atendimento

- O sistema trabalha com as prioridades **SP > SE > SG**.
- A seleção de chamadas evita repetir a mesma prioridade em sequência.
- Quando um cliente não comparece, pode ser realizada uma última chamada antes do registro de não comparecimento.
- O início e o encerramento do atendimento atualizam os registros operacionais e as informações exibidas no painel.
- As atualizações do painel são transmitidas por WebSocket, com reconexão e alternativa por polling.

## Testes e qualidade de código

Execute os comandos a partir da pasta `backend/`, utilizando o ambiente virtual criado na configuração.

**Windows (PowerShell):**

```powershell
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m ruff check app tests
.\.venv\Scripts\python.exe -m mypy app
```

O teste de concorrência — com chamadas paralelas em múltiplos guichês — depende de `TEST_MYSQL_URL` configurada para um banco MySQL descartável.

## Estrutura do backend

```text
backend/
├── app/          # Aplicação FastAPI, domínio, serviços, repositórios,
│                 # modelos e observabilidade
├── alembic/      # Migrações do banco de dados
└── tests/        # Testes unitários, de integração e concorrência
```

## Documentação

Com a API em execução, acesse:

- Swagger UI: http://localhost:8000/docs
- ReDoc: http://localhost:8000/redoc

Para regras de negócio, requisitos e diagramas da solução, consulte os documentos correspondentes no repositório principal, caso estejam disponíveis.

---

Desenvolvido como backend do **Sistema de Controle de Atendimento**.
