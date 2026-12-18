# Stage 1: build Angular
FROM node:22-alpine AS build
WORKDIR /app
COPY package*.json ./
RUN npm install
COPY . .
RUN npm run build

# Stage 2: nginx
FROM nginx:alpine
# Чистим дефолтный контент nginx, чтобы старый index.html не выиграл
RUN rm -rf /usr/share/nginx/html/*
# Angular 17+ кладёт в dist/<project>/browser/
COPY --from=build /app/dist/frontend/browser /usr/share/nginx/html
COPY nginx.conf /etc/nginx/conf.d/default.conf
EXPOSE 80
