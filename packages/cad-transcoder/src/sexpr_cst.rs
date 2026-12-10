//! Lossless S-Expression Concrete Syntax Tree (CST) preserving comments and formatting trivia.

use thiserror::Error;

#[derive(Debug, Error)]
pub enum CstError {
    #[error("Unexpected end of input at byte {0}")]
    UnexpectedEof(usize),
    #[error("Unmatched closing parenthesis at byte {0}")]
    UnmatchedClose(usize),
    #[error("Unterminated string literal starting at byte {0}")]
    UnterminatedString(usize),
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub enum CstKind {
    Atom(String),
    StringLit(String),
    List {
        children: Vec<CstNode>,
        closing_trivia: String,
    },
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct CstNode {
    pub leading_trivia: String,
    pub kind: CstKind,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct CstDocument {
    pub nodes: Vec<CstNode>,
    pub trailing_trivia: String,
}

impl CstDocument {
    /// Parse KiCad S-expressions into a lossless CST retaining every comment and whitespace byte.
    pub fn parse(input: &str) -> Result<Self, CstError> {
        let mut cursor = Cursor::new(input);
        let mut nodes = Vec::new();
        loop {
            let trivia = cursor.take_trivia();
            if cursor.is_eof() {
                return Ok(Self {
                    nodes,
                    trailing_trivia: trivia,
                });
            }
            if cursor.peek() == Some(')') {
                return Err(CstError::UnmatchedClose(cursor.pos));
            }
            nodes.push(cursor.parse_node(trivia)?);
        }
    }

    /// Render the CST back to an exact S-expression string preserving untouched trivia verbatim.
    pub fn to_string_lossless(&self) -> String {
        let mut out = String::new();
        for node in &self.nodes {
            node.write_to(&mut out);
        }
        out.push_str(&self.trailing_trivia);
        out
    }
}

impl CstNode {
    pub fn write_to(&self, out: &mut String) {
        out.push_str(&self.leading_trivia);
        match &self.kind {
            CstKind::Atom(s) => out.push_str(s),
            CstKind::StringLit(s) => {
                out.push('"');
                for c in s.chars() {
                    match c {
                        '"' => out.push_str("\\\""),
                        '\\' => out.push_str("\\\\"),
                        '\n' => out.push_str("\\n"),
                        '\r' => out.push_str("\\r"),
                        '\t' => out.push_str("\\t"),
                        other => out.push(other),
                    }
                }
                out.push('"');
            }
            CstKind::List {
                children,
                closing_trivia,
            } => {
                out.push('(');
                for ch in children {
                    ch.write_to(out);
                }
                out.push_str(closing_trivia);
                out.push(')');
            }
        }
    }

    pub fn head_tag(&self) -> Option<&str> {
        match &self.kind {
            CstKind::List { children, .. } => match children.first().map(|n| &n.kind) {
                Some(CstKind::Atom(s)) => Some(s.as_str()),
                _ => None,
            },
            _ => None,
        }
    }

    pub fn atom_or_str(&self) -> Option<&str> {
        match &self.kind {
            CstKind::Atom(s) | CstKind::StringLit(s) => Some(s.as_str()),
            _ => None,
        }
    }

    pub fn children(&self) -> &[CstNode] {
        match &self.kind {
            CstKind::List { children, .. } => children.as_slice(),
            _ => &[],
        }
    }

    pub fn children_mut(&mut self) -> Option<&mut Vec<CstNode>> {
        match &mut self.kind {
            CstKind::List { children, .. } => Some(children),
            _ => None,
        }
    }

    pub fn find_child(&self, tag: &str) -> Option<&CstNode> {
        self.children()
            .iter()
            .skip(1)
            .find(|c| c.head_tag() == Some(tag))
    }

    pub fn find_child_mut(&mut self, tag: &str) -> Option<&mut CstNode> {
        self.children_mut()?
            .iter_mut()
            .skip(1)
            .find(|c| c.head_tag() == Some(tag))
    }

    pub fn find_children(&self, tag: &str) -> Vec<&CstNode> {
        self.children()
            .iter()
            .skip(1)
            .filter(|c| c.head_tag() == Some(tag))
            .collect()
    }
}

struct Cursor<'a> {
    src: &'a str,
    pos: usize,
}

impl<'a> Cursor<'a> {
    fn new(src: &'a str) -> Self {
        Self { src, pos: 0 }
    }

    fn is_eof(&self) -> bool {
        self.pos >= self.src.len()
    }

    fn peek(&self) -> Option<char> {
        self.src[self.pos..].chars().next()
    }

    fn advance(&mut self) -> Option<char> {
        let ch = self.peek()?;
        self.pos += ch.len_utf8();
        Some(ch)
    }

    fn take_trivia(&mut self) -> String {
        let start = self.pos;
        while let Some(c) = self.peek() {
            if c.is_whitespace() {
                let _ = self.advance();
            } else if c == ';' || c == '#' {
                while let Some(cc) = self.advance() {
                    if cc == '\n' {
                        break;
                    }
                }
            } else {
                break;
            }
        }
        self.src[start..self.pos].to_string()
    }

    fn parse_node(&mut self, leading_trivia: String) -> Result<CstNode, CstError> {
        match self.peek() {
            Some('(') => {
                let _ = self.advance();
                let mut children = Vec::new();
                loop {
                    let trivia = self.take_trivia();
                    match self.peek() {
                        Some(')') => {
                            let _ = self.advance();
                            return Ok(CstNode {
                                leading_trivia,
                                kind: CstKind::List {
                                    children,
                                    closing_trivia: trivia,
                                },
                            });
                        }
                        None => return Err(CstError::UnexpectedEof(self.pos)),
                        Some(_) => children.push(self.parse_node(trivia)?),
                    }
                }
            }
            Some('"') => {
                let start_pos = self.pos;
                let _ = self.advance();
                let mut val = String::new();
                loop {
                    match self.advance() {
                        Some('\\') => match self.advance() {
                            Some('n') => val.push('\n'),
                            Some('r') => val.push('\r'),
                            Some('t') => val.push('\t'),
                            Some(other) => val.push(other),
                            None => return Err(CstError::UnterminatedString(start_pos)),
                        },
                        Some('"') => {
                            return Ok(CstNode {
                                leading_trivia,
                                kind: CstKind::StringLit(val),
                            });
                        }
                        Some(other) => val.push(other),
                        None => return Err(CstError::UnterminatedString(start_pos)),
                    }
                }
            }
            Some(_) => {
                let start = self.pos;
                while let Some(c) = self.peek() {
                    if c.is_whitespace() || matches!(c, '(' | ')' | '"') {
                        break;
                    }
                    let _ = self.advance();
                }
                Ok(CstNode {
                    leading_trivia,
                    kind: CstKind::Atom(self.src[start..self.pos].to_string()),
                })
            }
            None => Err(CstError::UnexpectedEof(self.pos)),
        }
    }
}
