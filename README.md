# Smart Person AI

Django app for searching and managing person records. Application pages are
public: anyone can view, add, edit, delete, import, and export person records.
Do not use this deployment mode with private person data.

## Local development

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser  # optional; only for protected /admin/ access
python manage.py runserver
```

By default, local development uses the ignored `db.sqlite3` file. To use MySQL
or PostgreSQL, set `DATABASE_URL` in the environment. Never commit database
files or credentials.

AI search uses the OpenAI API. Set `OPENAI_API_KEY` in your environment before
running searches. `OPENAI_MODEL` is optional and defaults to `gpt-4o-mini`.
Search questions and extracted text from uploaded documents are sent to OpenAI;
do not submit sensitive information unless your use of that service permits it.

## Render deployment

1. Push this repository to a private GitHub repository and connect it to Render.
2. Create the Render Blueprint from `render.yaml`. Review Render's current
   service and database charges before provisioning; the Blueprint uses
   persistent paid service tiers.
3. Set `OPENAI_API_KEY` in the Render service environment. Do not commit API
   keys or tokens.
4. Create a superuser only if you need the protected Django admin at `/admin/`.
5. The local database is intentionally excluded from Git and is not copied to
   the hosted database.

The Render Blueprint configures PostgreSQL, HTTPS, static files, database
migrations, and a generated Django secret key. `DJANGO_DEBUG` is disabled for
the hosted service.

## Vercel deployment

Vercel detects this Django project from `manage.py` and serves its static files
from the CDN. Import the GitHub repository in Vercel and set these project
environment variables before deploying:

- `DJANGO_SECRET_KEY`: a newly generated, private Django secret.
- `DJANGO_DEBUG`: `false`.
- `DATABASE_URL`: the connection string for a persistent MySQL or PostgreSQL
  database.
- `DATABASE_SSL_CA_CERT_BASE64`: optional base64-encoded PEM CA certificate
  when the database uses a private or self-signed CA.
- `OPENAI_API_KEY`: an API key for OpenAI.
- `OPENAI_MODEL`: optional; defaults to `gpt-4o-mini`.
- `ALLOWED_HOSTS`: add any custom domain not provided by Vercel's deployment
  environment.
- `CSRF_TRUSTED_ORIGINS`: optional for custom domains; Vercel deployment URLs
  and `*.vercel.app` origins are trusted automatically by Django.

Use a persistent database with a connection URL that Vercel can reach. Do not
copy Railway's `${{...}}` variable references or use a Railway private-domain
host in Vercel: those references are expanded by Railway, not Vercel, and its
private network is not reachable from Vercel. Set `DATABASE_URL` to the
complete, externally reachable connection URL provided by your database host,
then redeploy. An unresolved template in `DATABASE_URL` causes Django to stop
with a configuration error instead of attempting a connection to the
placeholder.

For Railway MySQL, also set `DATABASE_SSL_CA_CERT_BASE64` to the base64-encoded
PEM CA certificate from the MySQL server's certificate chain. Django validates
the certificate against this CA; hostname checking is disabled for this custom
CA because Railway's generated MySQL certificate does not match its public TCP
proxy hostname. Railway's generated certificate also omits an X.509 extension
required by strict-mode checks, so those extension-policy checks are relaxed;
certificate-chain validation against the configured CA remains required.
Leave this variable unset for databases using a publicly trusted certificate.

Vercel's function filesystem is not persistent, so SQLite is suitable only for
local development. This project's Vercel build does not run database
migrations; after configuring the database, run
`python manage.py migrate --noinput` against it once. The application routes do
not require a sign-in; `/admin/` remains protected and requires a superuser.
Never commit database URLs, secrets, or local environment files.
