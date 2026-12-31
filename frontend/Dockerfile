# Build the portal, then serve the built files with Caddy.
FROM node:22-slim AS build
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
# Copy named files only, so frontend/.env and node_modules stay out of the image.
COPY index.html tsconfig.json vite.config.ts ./
COPY src ./src
# Vite writes these values into the bundle. Changing one needs a rebuild.
ARG VITE_API_URL
ARG VITE_SUPABASE_URL
ARG VITE_SUPABASE_PUBLIC_KEY
ENV VITE_API_URL=$VITE_API_URL \
    VITE_SUPABASE_URL=$VITE_SUPABASE_URL \
    VITE_SUPABASE_PUBLIC_KEY=$VITE_SUPABASE_PUBLIC_KEY
# Without these the portal would call localhost and have no sign-in.
RUN test -n "$VITE_API_URL" && test -n "$VITE_SUPABASE_URL" && test -n "$VITE_SUPABASE_PUBLIC_KEY" \
    || { echo "Set VITE_API_URL, VITE_SUPABASE_URL and VITE_SUPABASE_PUBLIC_KEY as build arguments" >&2; exit 1; }
RUN npm run build

FROM caddy:2-alpine
COPY --from=build /app/dist /srv
