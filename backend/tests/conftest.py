import os

# Set before the app is imported. Environment variables win over .env, so the
# tests never touch the real Supabase or Clerk.
os.environ.update(
    DATABASE_URL="postgresql://test:test@localhost:1/test",
    CLERK_JWKS_URL="https://clerk.invalid/jwks.json",
    CLERK_ISSUER="https://clerk.invalid",
    EXPO_ACCESS_TOKEN="",
    RUN_WORKER_IN_API="false",
    CLERK_WEBHOOK_SIGNING_SECRET="whsec_dGVzdC1zZWNyZXQ=",
)
