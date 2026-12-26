//! Safe recursive-descent formula validator mirroring `arena_triggers.py`.
//!
//! Only syntax / variable / function validation is required for the M2 trigger
//! control-state endpoints; expressions are stored verbatim and never evaluated
//! with platform-owned logic.

const ALLOWED_VARS: [&str; 24] = [
    "close", "c", "open", "o", "high", "h", "low", "l", "volume", "v", "flow", "hl2", "hlc3",
    "ohlc4", "vwap", "delta_15s", "delta_1s", "vol_15s_bps", "vwap_diff_bps", "fire_score",
    "roe_pct", "remaining_seconds", "position_side", "stacks",
];

const ALLOWED_FUNCS: [&str; 11] = [
    "ema", "sma", "rsi", "stdev", "highest", "lowest", "shift", "abs", "min", "max",
    "clamp",
];

#[derive(Debug, Clone, PartialEq, Eq)]
enum TokenKind {
    Number,
    Identifier,
    Operator,
    LeftParen,
    RightParen,
    Comma,
    Eof,
}

#[derive(Debug, Clone)]
struct Token {
    kind: TokenKind,
    value: String,
}

fn tokenize(expr: &str) -> Result<Vec<Token>, String> {
    let chars: Vec<char> = expr.chars().collect();
    let mut tokens = Vec::new();
    let mut index = 0;
    while index < chars.len() {
        let character = chars[index];
        if character.is_whitespace() {
            index += 1;
            continue;
        }
        match character {
            '(' => {
                tokens.push(Token {
                    kind: TokenKind::LeftParen,
                    value: "(".to_string(),
                });
                index += 1;
            }
            ')' => {
                tokens.push(Token {
                    kind: TokenKind::RightParen,
                    value: ")".to_string(),
                });
                index += 1;
            }
            ',' => {
                tokens.push(Token {
                    kind: TokenKind::Comma,
                    value: ",".to_string(),
                });
                index += 1;
            }
            _ => {
                if index + 1 < chars.len() {
                    let two: String = chars[index..index + 2].iter().collect();
                    if matches!(two.as_str(), "&&" | "||" | ">=" | "<=" | "==" | "!=") {
                        tokens.push(Token {
                            kind: TokenKind::Operator,
                            value: two,
                        });
                        index += 2;
                        continue;
                    }
                }
                if matches!(character, '+' | '-' | '*' | '/' | '>' | '<' | '!') {
                    tokens.push(Token {
                        kind: TokenKind::Operator,
                        value: character.to_string(),
                    });
                    index += 1;
                    continue;
                }
                if character.is_ascii_digit()
                    || (character == '.'
                        && index + 1 < chars.len()
                        && chars[index + 1].is_ascii_digit())
                {
                    let start = index;
                    let mut dot_seen = false;
                    while index < chars.len()
                        && (chars[index].is_ascii_digit()
                            || (chars[index] == '.' && !dot_seen))
                    {
                        if chars[index] == '.' {
                            dot_seen = true;
                        }
                        index += 1;
                    }
                    tokens.push(Token {
                        kind: TokenKind::Number,
                        value: chars[start..index].iter().collect(),
                    });
                    continue;
                }
                if character.is_alphabetic() || character == '_' {
                    let start = index;
                    while index < chars.len()
                        && (chars[index].is_alphanumeric() || chars[index] == '_')
                    {
                        index += 1;
                    }
                    let raw: String = chars[start..index].iter().collect();
                    let lowered = raw.to_lowercase();
                    if matches!(lowered.as_str(), "and" | "or" | "not") {
                        let mapped = match lowered.as_str() {
                            "and" => "&&",
                            "or" => "||",
                            _ => "!",
                        };
                        tokens.push(Token {
                            kind: TokenKind::Operator,
                            value: mapped.to_string(),
                        });
                    } else {
                        tokens.push(Token {
                            kind: TokenKind::Identifier,
                            value: lowered,
                        });
                    }
                    continue;
                }
                return Err(format!(
                    "Unexpected character '{character}' at position {index}."
                ));
            }
        }
    }
    tokens.push(Token {
        kind: TokenKind::Eof,
        value: String::new(),
    });
    Ok(tokens)
}

struct Parser {
    tokens: Vec<Token>,
    pos: usize,
}

impl Parser {
    fn peek(&self) -> &Token {
        &self.tokens[self.pos]
    }

    fn consume(&mut self, kind: TokenKind, value: Option<&str>) -> Result<(), String> {
        let token = self.peek();
        if token.kind != kind {
            return Err(format!("Expected {:?}, got {:?} ('{}').", kind, token.kind, token.value));
        }
        if let Some(expected) = value {
            if token.value != expected {
                return Err(format!("Expected '{expected}', got '{}'.", token.value));
            }
        }
        self.pos += 1;
        Ok(())
    }

    fn parse(&mut self) -> Result<(), String> {
        self.parse_or()?;
        if self.peek().kind != TokenKind::Eof {
            return Err(format!("Unexpected token '{}'.", self.peek().value));
        }
        Ok(())
    }

    fn parse_or(&mut self) -> Result<(), String> {
        self.parse_and()?;
        while self.peek().kind == TokenKind::Operator && self.peek().value == "||" {
            self.pos += 1;
            self.parse_and()?;
        }
        Ok(())
    }

    fn parse_and(&mut self) -> Result<(), String> {
        self.parse_cmp()?;
        while self.peek().kind == TokenKind::Operator && self.peek().value == "&&" {
            self.pos += 1;
            self.parse_cmp()?;
        }
        Ok(())
    }

    fn parse_cmp(&mut self) -> Result<(), String> {
        self.parse_add()?;
        while self.peek().kind == TokenKind::Operator
            && matches!(self.peek().value.as_str(), ">" | ">=" | "<" | "<=" | "==" | "!=")
        {
            self.pos += 1;
            self.parse_add()?;
        }
        Ok(())
    }

    fn parse_add(&mut self) -> Result<(), String> {
        self.parse_mul()?;
        while self.peek().kind == TokenKind::Operator
            && matches!(self.peek().value.as_str(), "+" | "-")
        {
            self.pos += 1;
            self.parse_mul()?;
        }
        Ok(())
    }

    fn parse_mul(&mut self) -> Result<(), String> {
        self.parse_unary()?;
        while self.peek().kind == TokenKind::Operator
            && matches!(self.peek().value.as_str(), "*" | "/")
        {
            self.pos += 1;
            self.parse_unary()?;
        }
        Ok(())
    }

    fn parse_unary(&mut self) -> Result<(), String> {
        if self.peek().kind == TokenKind::Operator
            && matches!(self.peek().value.as_str(), "-" | "+" | "!")
        {
            self.pos += 1;
            return self.parse_unary();
        }
        self.parse_primary()
    }

    fn parse_primary(&mut self) -> Result<(), String> {
        let token = self.peek().clone();
        match token.kind {
            TokenKind::Number => {
                self.pos += 1;
                Ok(())
            }
            TokenKind::LeftParen => {
                self.pos += 1;
                self.parse_or()?;
                self.consume(TokenKind::RightParen, None)
            }
            TokenKind::Identifier => {
                self.pos += 1;
                let name = token.value;
                if self.peek().kind == TokenKind::LeftParen {
                    if !ALLOWED_FUNCS.contains(&name.as_str()) {
                        return Err(format!(
                            "Unknown function '{name}'. Allowed: {}.",
                            ALLOWED_FUNCS.join(", ")
                        ));
                    }
                    self.pos += 1;
                    let mut argc = 0;
                    if self.peek().kind != TokenKind::RightParen {
                        self.parse_or()?;
                        argc += 1;
                        while self.peek().kind == TokenKind::Comma {
                            self.pos += 1;
                            self.parse_or()?;
                            argc += 1;
                        }
                    }
                    self.consume(TokenKind::RightParen, None)?;
                    validate_arity(&name, argc)?;
                    Ok(())
                } else if name == "true" || name == "false" || ALLOWED_VARS.contains(&name.as_str()) {
                    Ok(())
                } else {
                    Err(format!(
                        "Unknown variable '{name}'. Allowed: {}.",
                        ALLOWED_VARS.join(", ")
                    ))
                }
            }
            _ => Err(format!(
                "Unexpected token '{}'.",
                if token.value.is_empty() {
                    format!("{:?}", token.kind)
                } else {
                    token.value
                }
            )),
        }
    }
}

fn validate_arity(name: &str, argc: usize) -> Result<(), String> {
    let (min, max) = match name {
        "abs" => (1, 1),
        "ema" | "sma" | "stdev" | "highest" | "lowest" | "shift" | "min" | "max" => (2, 2),
        "rsi" => (1, 2),
        "clamp" => (3, 3),
        _ => return Err(format!("Unknown function '{name}'.")),
    };
    if argc < min || argc > max {
        return Err(format!(
            "Function '{name}' expects {min}..{max} argument(s), got {argc}."
        ));
    }
    Ok(())
}

pub fn compile_formula(expr: &str) -> Result<(), String> {
    let cleaned = expr.trim();
    if cleaned.is_empty() {
        return Err("Formula expression cannot be empty.".to_string());
    }
    if cleaned.chars().count() > 400 {
        return Err("Formula expression exceeds 400 characters.".to_string());
    }
    let tokens = tokenize(cleaned)?;
    let mut parser = Parser { tokens, pos: 0 };
    parser.parse()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn accepts_supported_formulas_and_rejects_invalid_ones() {
        for expr in [
            "close > ema(close, 8) && flow > 0.2",
            "rsi(close) < 30 and vwap_diff_bps > 1.5",
            "clamp(roe_pct, -50, 50) >= 10",
            "!(position_side == 0) || true",
        ] {
            assert!(compile_formula(expr).is_ok(), "should compile: {expr}");
        }
        for expr in [
            "",
            "close > ",
            "evil(close)",
            "unknown_var > 1",
            "ema(close)",
            "clamp(1, 2)",
            "close @ 2",
            "close > 1 &&",
        ] {
            assert!(compile_formula(expr).is_err(), "should reject: {expr}");
        }
    }
}
