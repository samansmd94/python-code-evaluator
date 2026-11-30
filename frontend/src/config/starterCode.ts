type ExerciseSlug = "addition" | "division" | "greeting";

const starterCodeBySlug: Readonly<Record<ExerciseSlug, string>> = {
  addition: `def add(a, b):
    # TODO: Return the sum of both arguments.
    pass
`,
  division: `def divide(a, b):
    # TODO: Return the quotient and follow the zero-divisor requirement.
    pass
`,
  greeting: `def greet(name):
    # TODO: Build the greeting required by this exercise.
    pass
`,
};

/** Return the starter scaffold for a catalog slug, if one is configured. */
export function getStarterCode(slug: string): string | undefined {
  return Object.hasOwn(starterCodeBySlug, slug)
    ? starterCodeBySlug[slug as keyof typeof starterCodeBySlug]
    : undefined;
}
