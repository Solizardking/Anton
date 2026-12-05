# Build context: the ergo/ module directory.
FROM golang:1.22-bookworm AS build
WORKDIR /src
COPY go.mod go.sum ./
RUN go mod download
COPY . .
RUN CGO_ENABLED=0 GOOS=linux GOARCH=amd64 go build -trimpath -ldflags="-s -w" -o /out/aristotle-ergo ./cmd/aristotle-ergo

FROM gcr.io/distroless/static-debian12:nonroot
COPY --from=build /out/aristotle-ergo /aristotle-ergo
USER nonroot
ENTRYPOINT ["/aristotle-ergo"]
