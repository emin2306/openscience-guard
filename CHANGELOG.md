# Changelog

## 0.1.1

- Ignore query strings and fragments on DOI resolver URLs without dropping percent-encoded DOI characters.
- Reject empty reference lists instead of allowing an empty audit to pass.
- Flag a requested title comparison that cannot be performed because the index has no usable title.
