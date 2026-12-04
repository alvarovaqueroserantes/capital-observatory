-- 1800 map an instrument identifier (ISIN/CUSIP/ticker/name) to a provider
-- price symbol. This is a local mapping only: it fetches no prices, activates
-- no source and never turns a symbol into an identity or a filing fact.

CREATE TABLE IF NOT EXISTS instrument_symbol (
    scheme text NOT NULL,
    identifier text NOT NULL,
    symbol text NOT NULL,
    provider text NOT NULL,
    source text NOT NULL DEFAULT 'user',
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (scheme, identifier, provider)
);
