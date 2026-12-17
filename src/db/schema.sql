-- loan database and corpus table. seed_loans.py runs this file, it drops and recreates everything
-- money is numeric(12,2) (rupees with paise), rates are in percent

DROP TABLE IF EXISTS documents, repayment_schedule, loan_charges, loans, products, borrowers, lenders, chunks CASCADE;

CREATE TABLE lenders (
    lender_id         serial PRIMARY KEY,
    name              text NOT NULL UNIQUE,
    type              text NOT NULL CHECK (type IN ('NBFC-BL', 'NBFC-ML', 'NBFC-UL')),  -- base / middle / upper layer
    grievance_officer text NOT NULL,
    grievance_phone   text NOT NULL,   -- "contact" in the design, split so each part can be checked
    grievance_email   text NOT NULL,
    website           text NOT NULL
);

CREATE TABLE borrowers (
    borrower_id serial PRIMARY KEY,
    name        text NOT NULL,
    city        text NOT NULL
);

CREATE TABLE products (
    product_id       serial PRIMARY KEY,
    lender_id        int NOT NULL REFERENCES lenders,
    name             text NOT NULL,
    is_digital       boolean NOT NULL,
    cooling_off_days int,              -- CF para 11(1): at least one day for digital loans
    lsp_name         text,             -- lending service provider (app) for digital products, if any
    CHECK (NOT is_digital OR cooling_off_days >= 1),
    CHECK (is_digital OR (cooling_off_days IS NULL AND lsp_name IS NULL))
);

CREATE TABLE loans (
    loan_id         serial PRIMARY KEY,
    product_id      int NOT NULL REFERENCES products,
    borrower_id     int NOT NULL REFERENCES borrowers,
    principal       numeric(12,2) NOT NULL CHECK (principal > 0),
    annual_rate     numeric(6,3) NOT NULL CHECK (annual_rate >= 0 AND annual_rate < 100),
    tenure_months   int NOT NULL CHECK (tenure_months BETWEEN 1 AND 360),
    processing_fee  numeric(12,2) NOT NULL CHECK (processing_fee >= 0),
    other_charges   numeric(12,2) NOT NULL CHECK (other_charges >= 0),  -- sum of loan_charges
    apr_disclosed   numeric(6,2) NOT NULL,
    sanction_date   date NOT NULL,
    disbursal_date  date NOT NULL,
    CHECK (disbursal_date >= sanction_date),
    CHECK (processing_fee + other_charges < principal)
);

-- itemised other charges, so we can tell which one is missing from a KFS
CREATE TABLE loan_charges (
    loan_id     int NOT NULL REFERENCES loans ON DELETE CASCADE,
    charge_name text NOT NULL,
    amount      numeric(12,2) NOT NULL CHECK (amount > 0),
    payee       text NOT NULL CHECK (payee IN ('nbfc', 'third_party')),  -- KFS part 1 rows 8A and 8B
    PRIMARY KEY (loan_id, charge_name)
);

CREATE TABLE repayment_schedule (
    loan_id       int NOT NULL REFERENCES loans ON DELETE CASCADE,
    instalment_no int NOT NULL CHECK (instalment_no >= 1),
    due_date      date NOT NULL,
    amount        numeric(12,2) NOT NULL CHECK (amount > 0),
    principal_part numeric(12,2) NOT NULL,
    interest_part  numeric(12,2) NOT NULL,
    PRIMARY KEY (loan_id, instalment_no),
    CHECK (principal_part + interest_part = amount)
);

CREATE TABLE documents (
    doc_id    text PRIMARY KEY,
    loan_id   int REFERENCES loans,       -- null for real documents with no matching loan
    doc_type  text NOT NULL CHECK (doc_type IN ('kfs', 'sanction_letter', 'loan_agreement')),
    version   int NOT NULL DEFAULT 1,
    file_path text NOT NULL
);

-- rbi paragraphs, one row per chunk per version. embedding column comes with retrieval
CREATE TABLE chunks (
    para_id        text NOT NULL,
    version_tag    text NOT NULL,
    short          text NOT NULL,   -- CF, RBC, DL, KFS
    direction      text NOT NULL,
    part           text NOT NULL,   -- main text or an annex
    chapter        text,
    section        text,
    para_no        text,
    title          text,
    lead           text,
    text           text NOT NULL,
    notes          jsonb,           -- amendment footnotes
    deleted        boolean NOT NULL DEFAULT false,
    status         text NOT NULL,
    effective_date date,
    is_current     boolean NOT NULL,
    source_url     text,
    PRIMARY KEY (para_id, version_tag)
);

CREATE INDEX ON products (lender_id);
CREATE INDEX ON loans (product_id);
CREATE INDEX ON loans (borrower_id);
CREATE INDEX ON loans (sanction_date);
CREATE INDEX ON documents (loan_id);
CREATE INDEX ON chunks (is_current);

-- read-only user for the sql tool. select only on the allow-listed tables
-- (no borrowers: names are not needed for any check, and no chunks)
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'checker_ro') THEN
        CREATE ROLE checker_ro LOGIN PASSWORD 'checker_ro';  -- local docker db only
    END IF;
END
$$;
ALTER ROLE checker_ro SET statement_timeout = '5s';
ALTER ROLE checker_ro SET default_transaction_read_only = on;
REVOKE ALL ON ALL TABLES IN SCHEMA public FROM checker_ro;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE ON SCHEMA public TO checker_ro;
GRANT SELECT ON lenders, products, loans, loan_charges, repayment_schedule, documents TO checker_ro;
