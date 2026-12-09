import { markdownToSafeHtml } from './markdown';

describe('markdownToSafeHtml', () => {
  it('renders headings, paragraphs, emphasis, lists, and safe links', () => {
    const input = [
      '### Modlitwa',
      '',
      'Pierwszy akapit z **pogrubieniem** i *kursywą*.',
      '',
      '- Punkt 1',
      '- Punkt 2 z linkiem https://miriam.rzeszow.pl/kalendarz/.',
    ].join('\n');

    const html = markdownToSafeHtml(input);
    expect(html).toContain('<h3>Modlitwa</h3>');
    expect(html).toContain('<strong>pogrubieniem</strong>');
    expect(html).toContain('<em>kursywą</em>');
    expect(html).toContain('<ul><li>Punkt 1</li>');
    expect(html).toContain(
      '<a href="https://miriam.rzeszow.pl/kalendarz/" target="_blank" rel="noopener noreferrer">https://miriam.rzeszow.pl/kalendarz/</a>.',
    );
  });

  it('escapes raw HTML tags and ignores javascript: URLs', () => {
    const html = markdownToSafeHtml(
      '<script>alert(1)</script> [klik](javascript:alert(2))',
    );
    expect(html).not.toContain('<script>');
    expect(html).toContain('&lt;script&gt;alert(1)&lt;/script&gt;');
    expect(html).not.toContain('href="javascript:');
  });
});
