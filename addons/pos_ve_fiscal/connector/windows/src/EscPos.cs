using System;
using System.Collections.Generic;
using System.Drawing;
using System.Globalization;
using System.IO;
using System.Text;

namespace PosVeFiscalBridge
{
    /// <summary>Non-fiscal ESC/POS receipt builder for the Xprinter queue.</summary>
    public static class EscPos
    {
        public static byte[] BuildReceipt(Dictionary<string, object> payload)
        {
            int paperWidth = Json.ToInt(Json.Get(payload, "paper_width_mm"), 80);
            if (paperWidth == 0)
            {
                paperWidth = 80;
            }
            int width = paperWidth == 80 ? 48 : 32;
            List<byte> output = new List<byte>();
            // ESC @ resets the printer; ESC t 2 selects the PC850 code page
            // matching TfhkaProtocol.Cp850Encoding used for the receipt text.
            output.AddRange(new byte[] { 0x1B, 0x40, 0x1B, 0x74, 0x02 });

            Action<string> line = delegate(string text)
            {
                string safe = (text ?? "").Replace("\r", " ").Replace("\n", " ");
                List<string> chunks = Wrap(safe, width);
                foreach (string chunk in chunks)
                {
                    output.AddRange(Encode(chunk));
                    output.Add(0x0A);
                }
            };

            Action<string> centered = delegate(string text)
            {
                string value = text ?? "";
                if (value.Length > width)
                {
                    value = value.Substring(0, width);
                }
                int padding = Math.Max(0, (width - value.Length) / 2);
                line(new string(' ', padding) + value);
            };

            output.AddRange(new byte[] { 0x1B, 0x61, 0x01 });
            output.AddRange(new byte[] { 0x1B, 0x45, 0x01 });
            centered("RECIBO NO FISCAL");
            output.AddRange(new byte[] { 0x1B, 0x45, 0x00 });
            output.AddRange(new byte[] { 0x1B, 0x61, 0x00 });

            Dictionary<string, object> company = Json.AsObject(Json.Get(payload, "company"));
            if (company == null)
            {
                company = Json.NewObject();
            }
            line(Json.StrOr(Json.Get(company, "name", ""), ""));
            if (Json.Truthy(Json.Get(company, "vat", "")))
            {
                line("RIF: " + Json.PyStr(Json.Get(company, "vat", "")));
            }
            if (Json.Truthy(Json.Get(company, "street", "")))
            {
                line(Json.PyStr(Json.Get(company, "street", "")));
            }
            if (Json.Truthy(Json.Get(company, "city", "")))
            {
                line(Json.PyStr(Json.Get(company, "city", "")));
            }
            line(new string('-', width));
            line("Orden: " + Json.PyStr(Json.Get(payload, "order_reference", "")));
            line("Fecha: " + Json.PyStr(Json.Get(payload, "date", "")));
            if (Json.Truthy(Json.Get(payload, "customer", "")))
            {
                line("Cliente: " + Json.PyStr(Json.Get(payload, "customer", "")));
            }
            line(new string('-', width));

            List<object> items = Json.AsArray(Json.Get(payload, "lines"));
            if (items != null)
            {
                foreach (object rawItem in items)
                {
                    Dictionary<string, object> item = Json.AsObject(rawItem);
                    if (item == null)
                    {
                        continue;
                    }
                    string description = Json.StrOr(Json.Get(item, "description", "Producto"), "Producto");
                    if (description.Length > width)
                    {
                        description = description.Substring(0, width);
                    }
                    line(description);
                    string quantity = Json.PyStr(Json.Get(item, "quantity", "1"));
                    string subtotalUsd = Json.PyStr(Json.Get(item, "subtotal_usd", "0"));
                    string subtotalVes = Json.PyStr(Json.Get(item, "subtotal_ves", "0"));
                    string unitPriceUsd = Json.PyStr(Json.Get(item, "unit_price_usd", "0"));
                    line(quantity + " x USD " + unitPriceUsd + " = " + subtotalUsd + " USD");
                    line("    Bs " + subtotalVes);
                }
            }

            line(new string('-', width));
            line("TOTAL USD: " + Json.PyStr(Json.Get(payload, "total_usd", "0")));
            line("TOTAL Bs: " + Json.PyStr(Json.Get(payload, "total_ves", "0")));
            if (Json.Truthy(Json.Get(payload, "bcv_rate")))
            {
                line("Tasa BCV: " + Json.PyStr(Json.Get(payload, "bcv_rate")) + " Bs/USD");
            }

            List<object> payments = Json.AsArray(Json.Get(payload, "payments"));
            if (payments != null)
            {
                foreach (object rawPayment in payments)
                {
                    Dictionary<string, object> payment = Json.AsObject(rawPayment);
                    if (payment == null)
                    {
                        continue;
                    }
                    line(
                        Json.PyStr(Json.Get(payment, "method", "")) + ": " +
                        Json.PyStr(Json.Get(payment, "amount", "0")) + " " +
                        Json.PyStr(Json.Get(payment, "currency", "")));
                    if (Json.Truthy(Json.Get(payment, "amount_ves")))
                    {
                        line("    Bs " + Json.PyStr(Json.Get(payment, "amount_ves")));
                    }
                }
            }

            object changeVes = Json.Get(payload, "change_ves");
            decimal changeValue;
            bool hasChange = changeVes != null &&
                decimal.TryParse(
                    Json.PyStr(changeVes),
                    NumberStyles.Float,
                    CultureInfo.InvariantCulture,
                    out changeValue) &&
                changeValue != 0m;
            if (hasChange)
            {
                line("CAMBIO: USD " + Json.PyStr(Json.Get(payload, "change_usd", "0")));
                line("    Bs " + Json.PyStr(changeVes));
            }
            line(new string('-', width));

            List<object> footers = Json.AsArray(Json.Get(payload, "footer"));
            if (footers != null)
            {
                foreach (object footer in footers)
                {
                    centered(Json.PyStr(footer));
                }
            }
            line("");
            line("");
            if (Json.Truthy(Json.Get(payload, "cut")))
            {
                output.AddRange(new byte[] { 0x1D, 0x56, 0x00 });
            }
            return output.ToArray();
        }

        /// <summary>
        /// Convert a JPEG receipt rendered by the POS (Odoo OrderReceipt) into
        /// an ESC/POS raster bit image. The image is centered on the printable
        /// width and thresholded to monochrome for the thermal print head.
        /// </summary>
        public static byte[] BuildRasterReceipt(string imageBase64, int paperWidthMm, bool cut)
        {
            if (string.IsNullOrEmpty(imageBase64))
            {
                throw new InvalidOperationException("Receipt image is empty.");
            }
            byte[] imageBytes = Convert.FromBase64String(imageBase64.Trim());
            using (MemoryStream stream = new MemoryStream(imageBytes))
            using (Bitmap source = new Bitmap(stream))
            {
                int maxDots = paperWidthMm == 58 ? 384 : 576;
                int sourceWidth = source.Width;
                int sourceHeight = source.Height;
                if (sourceWidth < 1 || sourceHeight < 1)
                {
                    throw new InvalidOperationException("Receipt image has invalid dimensions.");
                }
                double scale = sourceWidth * 2 <= maxDots
                    ? 2.0
                    : (double)maxDots / sourceWidth;
                int width = Math.Max(1, (int)Math.Round(sourceWidth * scale));
                if (width > maxDots)
                {
                    scale *= (double)maxDots / width;
                    width = maxDots;
                }
                int height = Math.Max(1, (int)Math.Round(sourceHeight * scale));
                if (height > 4000)
                {
                    throw new InvalidOperationException("Receipt image is too tall.");
                }
                int bytesPerRow = maxDots / 8;
                int left = Math.Max(0, (maxDots - width) / 2);
                List<byte> raster = new List<byte>(bytesPerRow * height);
                for (int y = 0; y < height; y++)
                {
                    int sourceY = Math.Min(sourceHeight - 1, (int)(y / scale));
                    byte[] row = new byte[bytesPerRow];
                    for (int x = 0; x < width; x++)
                    {
                        int sourceX = Math.Min(sourceWidth - 1, (int)(x / scale));
                        Color color = source.GetPixel(sourceX, sourceY);
                        int luminance = (color.R * 299 + color.G * 587 + color.B * 114) / 1000;
                        if (luminance < 160)
                        {
                            int dot = left + x;
                            row[dot >> 3] |= (byte)(0x80 >> (dot & 7));
                        }
                    }
                    raster.AddRange(row);
                }

                List<byte> output = new List<byte>();
                output.AddRange(new byte[] { 0x1B, 0x40 });
                output.AddRange(new byte[] { 0x1B, 0x61, 0x00 });
                output.AddRange(new byte[]
                {
                    0x1D, 0x76, 0x30, 0x00,
                    (byte)(bytesPerRow & 0xFF), (byte)(bytesPerRow >> 8),
                    (byte)(height & 0xFF), (byte)(height >> 8)
                });
                output.AddRange(raster);
                output.AddRange(new byte[] { 0x1B, 0x64, 0x03 });
                if (cut)
                {
                    output.AddRange(new byte[] { 0x1D, 0x56, 0x00 });
                }
                return output.ToArray();
            }
        }

        private static byte[] Encode(string text)
        {
            string safe = (text ?? "").Replace("\r", " ").Replace("\n", " ");
            StringBuilder filtered = new StringBuilder(safe.Length);
            foreach (char character in safe)
            {
                if (character >= 32)
                {
                    filtered.Append(character);
                }
            }
            return TfhkaProtocol.Cp850Encoding.GetBytes(filtered.ToString());
        }

        /// <summary>Port of textwrap.wrap used by the reference bridge.</summary>
        private static List<string> Wrap(string text, int width)
        {
            if (text == null)
            {
                text = "";
            }
            List<string> chunks = new List<string>();
            int index = 0;
            while (index < text.Length)
            {
                char c = text[index];
                if (char.IsWhiteSpace(c))
                {
                    StringBuilder whitespace = new StringBuilder();
                    while (index < text.Length && char.IsWhiteSpace(text[index]))
                    {
                        whitespace.Append(' ');
                        index++;
                    }
                    chunks.Add(whitespace.ToString());
                }
                else
                {
                    StringBuilder word = new StringBuilder();
                    while (index < text.Length && !char.IsWhiteSpace(text[index]))
                    {
                        word.Append(text[index]);
                        index++;
                    }
                    chunks.Add(word.ToString());
                }
            }
            chunks.Reverse();
            List<string> lines = new List<string>();
            int safety = 0;
            while (chunks.Count > 0 && safety++ < 100000)
            {
                List<string> current = new List<string>();
                int currentLength = 0;
                if (lines.Count > 0 && chunks[chunks.Count - 1].Trim().Length == 0)
                {
                    chunks.RemoveAt(chunks.Count - 1);
                }
                while (chunks.Count > 0)
                {
                    string chunk = chunks[chunks.Count - 1];
                    if (currentLength + chunk.Length <= width)
                    {
                        current.Add(chunk);
                        chunks.RemoveAt(chunks.Count - 1);
                        currentLength += chunk.Length;
                    }
                    else
                    {
                        break;
                    }
                }
                if (chunks.Count > 0 && chunks[chunks.Count - 1].Length > width)
                {
                    int spaceLeft = width - currentLength;
                    if (spaceLeft > 0)
                    {
                        string chunk = chunks[chunks.Count - 1];
                        int take = Math.Min(spaceLeft, chunk.Length);
                        current.Add(chunk.Substring(0, take));
                        chunks[chunks.Count - 1] = chunk.Substring(take);
                        currentLength += take;
                    }
                }
                if (current.Count > 0 && current[current.Count - 1].Trim().Length == 0)
                {
                    currentLength -= current[current.Count - 1].Length;
                    current.RemoveAt(current.Count - 1);
                }
                if (current.Count > 0)
                {
                    lines.Add(string.Concat(current.ToArray()));
                }
                else if (chunks.Count > 0)
                {
                    // Defensive progress guard for degenerate whitespace-only states.
                    string leftover = chunks[chunks.Count - 1];
                    chunks.RemoveAt(chunks.Count - 1);
                    if (leftover.Length > 0)
                    {
                        lines.Add(leftover.Substring(0, Math.Min(width, leftover.Length)));
                    }
                }
            }
            if (lines.Count == 0)
            {
                lines.Add("");
            }
            return lines;
        }
    }
}
