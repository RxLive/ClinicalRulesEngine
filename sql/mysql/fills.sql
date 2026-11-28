-- fills: Surescripts medication history for the population, prior year through run date.
-- Fill date = last_fill_date (the field Domo flows 179/239 use). Source type = source_qualifier
-- (PY = PBM/payer claim, P2 = pharmacy dispensing record). NDC only when the product code qualifier is ND.
-- Bind parameters: :start_date, :end_date, :no_affiliate_filter, :affiliate_ids, :excluded_org_ids
WITH pop AS (
    SELECT patient_id
    FROM (
        SELECT c.patient_id, c.organization_id, c.organization_affiliate_id,
               ROW_NUMBER() OVER (PARTITION BY c.patient_id ORDER BY c.id DESC) AS rn
        FROM consultations c
        WHERE c.deleted_at IS NULL
    ) l
    WHERE l.rn = 1
      AND (:no_affiliate_filter = 1 OR l.organization_affiliate_id IN :affiliate_ids)
      AND l.organization_id NOT IN :excluded_org_ids
)
SELECT
    m.patient_id                                   AS patient_id,
    m.last_fill_date                               AS fill_date,
    m.days_supply                                  AS days_supply,
    m.quantity                                     AS quantity,
    CASE WHEN UPPER(COALESCE(m.drug_product_code_qualifier, '')) = 'ND'
         THEN m.drug_product_code ELSE '' END      AS ndc,
    m.drug_product_code                            AS drug_product_code,
    m.drug_product_code_qualifier                  AS drug_product_code_qualifier,
    m.drug_description                             AS drug_name,
    m.pharmacy_ncpdpid                             AS pharmacy_id,
    m.source_qualifier                             AS source_type,
    m.written_date                                 AS written_date,
    m.fill_number                                  AS fill_number,
    m.updated_at                                   AS updated_at
FROM sure_scripts_patient_medications m
JOIN pop p ON p.patient_id = m.patient_id
WHERE m.last_fill_date >= :start_date
  AND m.last_fill_date <= :end_date
