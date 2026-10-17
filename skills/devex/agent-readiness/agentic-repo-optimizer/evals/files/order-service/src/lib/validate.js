function validate(input, schema) {
  const errors = [];
  for (const [field, type] of Object.entries(schema)) {
    if (typeof input[field] !== type) {
      errors.push(`${field} must be a ${type}`);
    }
  }
  return errors;
}

module.exports = { validate };
