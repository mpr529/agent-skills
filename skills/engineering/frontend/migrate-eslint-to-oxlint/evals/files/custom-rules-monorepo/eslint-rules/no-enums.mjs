export default {
  meta: { type: "problem", schema: [] },
  create(context) {
    return { TSEnumDeclaration(node) { context.report({ node, message: "Use a union type, not an enum." }); } };
  },
};
