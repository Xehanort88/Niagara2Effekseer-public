using System;
using System.IO;
using System.Text;

namespace Niagara2Efk
{
	/// <summary>
	/// The chunk list of an .efkefc: "EFKE", a version, then chunks of a four-letter tag, a size and the data.
	/// Effekseer's editor and tools keep the editor data in an EDIT chunk. A runtime-only export holds only the
	/// runtime's INFO and BIN_, and every command here reads the editor data, so it cannot load one: upstream
	/// Core.LoadFromXml then fails on a null document with a NullReferenceException (project audit 2026-11-29:
	/// four such files at the root of ASSEMBLER TEST PROJECT/effects).
	/// </summary>
	static class EfkChunks
	{
		public const string NoEditorData = "no editor data (no EDIT chunk, only the runtime's chunks): the tools read the editor data, so they cannot read this effect";

		/// <summary>True only for a well-formed EFKE chunk list without an EDIT chunk. Anything else, a broken
		/// file included, gives false and keeps the error it gave before.</summary>
		public static bool LacksEditorData(string path)
		{
			try
			{
				using var stream = File.OpenRead(path);
				using var reader = new BinaryReader(stream);
				if (stream.Length < 8 || Encoding.ASCII.GetString(reader.ReadBytes(4)) != "EFKE") return false;
				reader.ReadUInt32();
				while (stream.Position + 8 <= stream.Length)
				{
					string tag = Encoding.ASCII.GetString(reader.ReadBytes(4));
					uint size = reader.ReadUInt32();
					if (tag == "EDIT") return false;
					if (size > stream.Length - stream.Position) return false;   // not a chunk list this reads
					stream.Position += size;
				}
				return stream.Position == stream.Length;
			}
			catch (IOException) { return false; }
			catch (UnauthorizedAccessException) { return false; }
		}
	}
}
