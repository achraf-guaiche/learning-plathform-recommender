# The browsers in this image match @playwright/test 1.66.0.
FROM mcr.microsoft.com/playwright:v1.66.0-noble
WORKDIR /e2e
RUN chown pwuser:pwuser /e2e
USER pwuser
COPY --chown=pwuser:pwuser package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY --chown=pwuser:pwuser . .
CMD ["npx", "playwright", "test"]
