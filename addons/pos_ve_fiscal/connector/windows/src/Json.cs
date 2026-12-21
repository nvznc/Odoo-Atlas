using System;
using System.Collections;
using System.Collections.Generic;
using System.Globalization;
using System.Text;

namespace PosVeFiscalBridge
{
    public class JsonParseException : Exception
    {
        public JsonParseException(string message) : base(message) { }
    }

    /// <summary>
    /// Minimal strict JSON parser/serializer with a Python-compatible canonical
    /// form (sorted keys, no whitespace, UTF-8 characters unescaped) used to
    /// hash job payloads.
    /// </summary>
    public static class Json
    {
        public static Dictionary<string, object> NewObject()
        {
            return new Dictionary<string, object>(StringComparer.Ordinal);
        }

        public static List<object> NewArray()
        {
            return new List<object>();
        }

        public static object Parse(string text)
        {
            if (text == null)
            {
                throw new JsonParseException("Empty JSON document.");
            }
            Parser parser = new Parser(text);
            object value = parser.ParseValue();
            parser.SkipWhitespace();
            if (!parser.AtEnd)
            {
                throw new JsonParseException("Extra data after JSON value.");
            }
            return value;
        }

        public static string Stringify(object value)
        {
            return Stringify(value, false);
        }

        public static string Canonical(object value)
        {
            return Stringify(value, true);
        }

        private static string Stringify(object value, bool canonical)
        {
            StringBuilder builder = new StringBuilder();
            WriteValue(builder, value, canonical);
            return builder.ToString();
        }

        private static void WriteValue(StringBuilder builder, object value, bool canonical)
        {
            if (value == null)
            {
                builder.Append("null");
                return;
            }
            if (value is bool)
            {
                builder.Append(((bool)value) ? "true" : "false");
                return;
            }
            if (value is string)
            {
                WriteString(builder, (string)value);
                return;
            }
            if (value is int)
            {
                builder.Append(((int)value).ToString(CultureInfo.InvariantCulture));
                return;
            }
            if (value is long)
            {
                builder.Append(((long)value).ToString(CultureInfo.InvariantCulture));
                return;
            }
            if (value is double)
            {
                double number = (double)value;
                if (double.IsNaN(number) || double.IsInfinity(number))
                {
                    throw new InvalidOperationException("Non-finite number cannot be serialized.");
                }
                builder.Append(number.ToString("R", CultureInfo.InvariantCulture));
                return;
            }
            if (value is decimal)
            {
                builder.Append(((decimal)value).ToString(CultureInfo.InvariantCulture));
                return;
            }
            IDictionary<string, object> map = value as IDictionary<string, object>;
            if (map != null)
            {
                builder.Append('{');
                List<string> keys = new List<string>(map.Keys);
                if (canonical)
                {
                    keys.Sort(StringComparer.Ordinal);
                }
                bool first = true;
                foreach (string key in keys)
                {
                    if (!first)
                    {
                        builder.Append(',');
                    }
                    first = false;
                    WriteString(builder, key);
                    builder.Append(':');
                    WriteValue(builder, map[key], canonical);
                }
                builder.Append('}');
                return;
            }
            IEnumerable sequence = value as IEnumerable;
            if (sequence != null)
            {
                builder.Append('[');
                bool first = true;
                foreach (object item in sequence)
                {
                    if (!first)
                    {
                        builder.Append(',');
                    }
                    first = false;
                    WriteValue(builder, item, canonical);
                }
                builder.Append(']');
                return;
            }
            throw new InvalidOperationException("Unsupported JSON value type: " + value.GetType().FullName);
        }

        private static void WriteString(StringBuilder builder, string value)
        {
            builder.Append('"');
            foreach (char character in value)
            {
                switch (character)
                {
                    case '"': builder.Append("\\\""); break;
                    case '\\': builder.Append("\\\\"); break;
                    case '\b': builder.Append("\\b"); break;
                    case '\f': builder.Append("\\f"); break;
                    case '\n': builder.Append("\\n"); break;
                    case '\r': builder.Append("\\r"); break;
                    case '\t': builder.Append("\\t"); break;
                    default:
                        if (character < 0x20)
                        {
                            builder.Append("\\u");
                            builder.Append(((int)character).ToString("x4", CultureInfo.InvariantCulture));
                        }
                        else
                        {
                            builder.Append(character);
                        }
                        break;
                }
            }
            builder.Append('"');
        }

        public static object Clone(object value)
        {
            if (value == null)
            {
                return null;
            }
            IDictionary<string, object> map = value as IDictionary<string, object>;
            if (map != null)
            {
                Dictionary<string, object> copy = NewObject();
                foreach (KeyValuePair<string, object> pair in map)
                {
                    copy[pair.Key] = Clone(pair.Value);
                }
                return copy;
            }
            IList list = value as IList;
            if (list != null && !(value is string))
            {
                List<object> copy = NewArray();
                foreach (object item in list)
                {
                    copy.Add(Clone(item));
                }
                return copy;
            }
            return value;
        }

        public static Dictionary<string, object> CloneObject(Dictionary<string, object> value)
        {
            if (value == null)
            {
                return null;
            }
            return (Dictionary<string, object>)Clone(value);
        }

        // ---- access helpers with Python-like semantics ----

        public static object Get(Dictionary<string, object> map, string key)
        {
            object value;
            if (map != null && map.TryGetValue(key, out value))
            {
                return value;
            }
            return null;
        }

        public static object Get(Dictionary<string, object> map, string key, object fallback)
        {
            object value;
            if (map != null && map.TryGetValue(key, out value))
            {
                return value;
            }
            return fallback;
        }

        public static Dictionary<string, object> AsObject(object value)
        {
            return value as Dictionary<string, object>;
        }

        public static List<object> AsArray(object value)
        {
            return value as List<object>;
        }

        public static string AsString(object value)
        {
            return value as string;
        }

        public static bool Truthy(object value)
        {
            if (value == null)
            {
                return false;
            }
            if (value is bool)
            {
                return (bool)value;
            }
            if (value is string)
            {
                return ((string)value).Length > 0;
            }
            if (value is int)
            {
                return (int)value != 0;
            }
            if (value is long)
            {
                return (long)value != 0;
            }
            if (value is double)
            {
                double d = (double)value;
                return d != 0.0 && !double.IsNaN(d);
            }
            if (value is decimal)
            {
                return (decimal)value != 0m;
            }
            ICollection collection = value as ICollection;
            if (collection != null)
            {
                return collection.Count > 0;
            }
            return true;
        }

        /// <summary>Approximation of Python str(value).</summary>
        public static string PyStr(object value)
        {
            if (value == null)
            {
                return "None";
            }
            if (value is string)
            {
                return (string)value;
            }
            if (value is bool)
            {
                return ((bool)value) ? "True" : "False";
            }
            if (value is int)
            {
                return ((int)value).ToString(CultureInfo.InvariantCulture);
            }
            if (value is long)
            {
                return ((long)value).ToString(CultureInfo.InvariantCulture);
            }
            if (value is double)
            {
                return ((double)value).ToString("R", CultureInfo.InvariantCulture);
            }
            if (value is decimal)
            {
                return ((decimal)value).ToString(CultureInfo.InvariantCulture);
            }
            return Convert.ToString(value, CultureInfo.InvariantCulture);
        }

        /// <summary>Python: str(value or fallback) when value is falsey.</summary>
        public static string StrOr(object value, string fallback)
        {
            if (!Truthy(value))
            {
                return fallback;
            }
            return PyStr(value);
        }

        public static int ToInt(object value, int fallback)
        {
            if (value == null)
            {
                return fallback;
            }
            if (value is int)
            {
                return (int)value;
            }
            if (value is long)
            {
                long l = (long)value;
                if (l >= int.MinValue && l <= int.MaxValue)
                {
                    return (int)l;
                }
                return fallback;
            }
            if (value is double)
            {
                double d = (double)value;
                if (double.IsNaN(d) || double.IsInfinity(d))
                {
                    return fallback;
                }
                return (int)Math.Truncate(d);
            }
            if (value is decimal)
            {
                return (int)Math.Truncate((decimal)value);
            }
            if (value is string)
            {
                int parsed;
                if (int.TryParse(((string)value).Trim(), NumberStyles.Integer, CultureInfo.InvariantCulture, out parsed))
                {
                    return parsed;
                }
                return fallback;
            }
            if (value is bool)
            {
                return ((bool)value) ? 1 : 0;
            }
            return fallback;
        }

        public static bool TryToLong(object value, out long result)
        {
            result = 0;
            if (value == null)
            {
                return false;
            }
            if (value is int)
            {
                result = (int)value;
                return true;
            }
            if (value is long)
            {
                result = (long)value;
                return true;
            }
            if (value is string)
            {
                return long.TryParse(((string)value).Trim(), NumberStyles.Integer, CultureInfo.InvariantCulture, out result);
            }
            if (value is double)
            {
                double d = (double)value;
                if (double.IsNaN(d) || double.IsInfinity(d))
                {
                    return false;
                }
                result = (long)Math.Truncate(d);
                return true;
            }
            return false;
        }

        private sealed class Parser
        {
            private readonly string _text;
            private int _position;

            public Parser(string text)
            {
                _text = text;
                _position = 0;
            }

            public bool AtEnd
            {
                get { return _position >= _text.Length; }
            }

            public void SkipWhitespace()
            {
                while (_position < _text.Length)
                {
                    char c = _text[_position];
                    if (c == ' ' || c == '\t' || c == '\r' || c == '\n')
                    {
                        _position++;
                    }
                    else
                    {
                        break;
                    }
                }
            }

            public object ParseValue()
            {
                SkipWhitespace();
                if (AtEnd)
                {
                    throw new JsonParseException("Unexpected end of JSON.");
                }
                char c = _text[_position];
                if (c == '{')
                {
                    return ParseObject();
                }
                if (c == '[')
                {
                    return ParseArray();
                }
                if (c == '"')
                {
                    return ParseString();
                }
                if (c == 't')
                {
                    ExpectLiteral("true");
                    return true;
                }
                if (c == 'f')
                {
                    ExpectLiteral("false");
                    return false;
                }
                if (c == 'n')
                {
                    ExpectLiteral("null");
                    return null;
                }
                if (c == '-' || (c >= '0' && c <= '9'))
                {
                    return ParseNumber();
                }
                throw new JsonParseException("Unexpected character in JSON.");
            }

            private void ExpectLiteral(string literal)
            {
                if (_position + literal.Length > _text.Length ||
                    string.CompareOrdinal(_text, _position, literal, 0, literal.Length) != 0)
                {
                    throw new JsonParseException("Invalid JSON literal.");
                }
                _position += literal.Length;
            }

            private Dictionary<string, object> ParseObject()
            {
                Dictionary<string, object> map = NewObject();
                _position++; // {
                SkipWhitespace();
                if (!AtEnd && _text[_position] == '}')
                {
                    _position++;
                    return map;
                }
                while (true)
                {
                    SkipWhitespace();
                    if (AtEnd || _text[_position] != '"')
                    {
                        throw new JsonParseException("Expected object key.");
                    }
                    string key = ParseString();
                    SkipWhitespace();
                    if (AtEnd || _text[_position] != ':')
                    {
                        throw new JsonParseException("Expected ':' after object key.");
                    }
                    _position++;
                    object value = ParseValue();
                    map[key] = value;
                    SkipWhitespace();
                    if (AtEnd)
                    {
                        throw new JsonParseException("Unterminated JSON object.");
                    }
                    char c = _text[_position];
                    if (c == ',')
                    {
                        _position++;
                        continue;
                    }
                    if (c == '}')
                    {
                        _position++;
                        return map;
                    }
                    throw new JsonParseException("Expected ',' or '}' in object.");
                }
            }

            private List<object> ParseArray()
            {
                List<object> list = NewArray();
                _position++; // [
                SkipWhitespace();
                if (!AtEnd && _text[_position] == ']')
                {
                    _position++;
                    return list;
                }
                while (true)
                {
                    list.Add(ParseValue());
                    SkipWhitespace();
                    if (AtEnd)
                    {
                        throw new JsonParseException("Unterminated JSON array.");
                    }
                    char c = _text[_position];
                    if (c == ',')
                    {
                        _position++;
                        continue;
                    }
                    if (c == ']')
                    {
                        _position++;
                        return list;
                    }
                    throw new JsonParseException("Expected ',' or ']' in array.");
                }
            }

            private string ParseString()
            {
                _position++; // opening quote
                StringBuilder builder = new StringBuilder();
                while (_position < _text.Length)
                {
                    char c = _text[_position++];
                    if (c == '"')
                    {
                        return builder.ToString();
                    }
                    if (c == '\\')
                    {
                        if (_position >= _text.Length)
                        {
                            throw new JsonParseException("Unterminated escape sequence.");
                        }
                        char escape = _text[_position++];
                        switch (escape)
                        {
                            case '"': builder.Append('"'); break;
                            case '\\': builder.Append('\\'); break;
                            case '/': builder.Append('/'); break;
                            case 'b': builder.Append('\b'); break;
                            case 'f': builder.Append('\f'); break;
                            case 'n': builder.Append('\n'); break;
                            case 'r': builder.Append('\r'); break;
                            case 't': builder.Append('\t'); break;
                            case 'u':
                                if (_position + 4 > _text.Length)
                                {
                                    throw new JsonParseException("Invalid unicode escape.");
                                }
                                int code = 0;
                                for (int i = 0; i < 4; i++)
                                {
                                    char hex = _text[_position++];
                                    int digit = HexDigit(hex);
                                    if (digit < 0)
                                    {
                                        throw new JsonParseException("Invalid unicode escape.");
                                    }
                                    code = (code << 4) | digit;
                                }
                                builder.Append((char)code);
                                break;
                            default:
                                throw new JsonParseException("Invalid escape sequence.");
                        }
                    }
                    else if (c < 0x20)
                    {
                        throw new JsonParseException("Invalid control character in string.");
                    }
                    else
                    {
                        builder.Append(c);
                    }
                }
                throw new JsonParseException("Unterminated JSON string.");
            }

            private static int HexDigit(char c)
            {
                if (c >= '0' && c <= '9') return c - '0';
                if (c >= 'a' && c <= 'f') return c - 'a' + 10;
                if (c >= 'A' && c <= 'F') return c - 'A' + 10;
                return -1;
            }

            private object ParseNumber()
            {
                int start = _position;
                if (_text[_position] == '-')
                {
                    _position++;
                }
                int digitStart = _position;
                while (_position < _text.Length && _text[_position] >= '0' && _text[_position] <= '9')
                {
                    _position++;
                }
                if (_position == digitStart)
                {
                    throw new JsonParseException("Invalid JSON number.");
                }
                bool isFloat = false;
                if (_position < _text.Length && _text[_position] == '.')
                {
                    isFloat = true;
                    _position++;
                    int fractionStart = _position;
                    while (_position < _text.Length && _text[_position] >= '0' && _text[_position] <= '9')
                    {
                        _position++;
                    }
                    if (_position == fractionStart)
                    {
                        throw new JsonParseException("Invalid JSON number.");
                    }
                }
                if (_position < _text.Length && (_text[_position] == 'e' || _text[_position] == 'E'))
                {
                    isFloat = true;
                    _position++;
                    if (_position < _text.Length && (_text[_position] == '+' || _text[_position] == '-'))
                    {
                        _position++;
                    }
                    int exponentStart = _position;
                    while (_position < _text.Length && _text[_position] >= '0' && _text[_position] <= '9')
                    {
                        _position++;
                    }
                    if (_position == exponentStart)
                    {
                        throw new JsonParseException("Invalid JSON number.");
                    }
                }
                string token = _text.Substring(start, _position - start);
                if (!isFloat)
                {
                    long integer;
                    if (long.TryParse(token, NumberStyles.Integer, CultureInfo.InvariantCulture, out integer))
                    {
                        return integer;
                    }
                }
                double number;
                if (!double.TryParse(token, NumberStyles.Float, CultureInfo.InvariantCulture, out number))
                {
                    throw new JsonParseException("Invalid JSON number.");
                }
                return number;
            }
        }
    }
}
