import { describe, expect, it } from 'vitest';
import { detectColumns } from './detectColumns';

describe('detectColumns', () => {
  it('maps synonyms to fields', () => {
    expect(detectColumns(['Obligation', 'Deadline', 'Assignee', 'Recurrence'])).toEqual({
      name: 'Obligation',
      dueDate: 'Deadline',
      owner: 'Assignee',
      frequency: 'Recurrence',
    });
  });

  it('ignores case and surrounding whitespace', () => {
    expect(detectColumns(['  NAME ', 'due date'])).toEqual({ name: '  NAME ', dueDate: 'due date' });
  });

  it('picks the first matching column', () => {
    expect(detectColumns(['Deadline', 'Due']).dueDate).toBe('Deadline');
  });

  it('leaves unmatched fields out', () => {
    expect(detectColumns(['Notes'])).toEqual({});
  });
});
