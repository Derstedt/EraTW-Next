using System;
using System.Collections.Generic;
using System.Linq;
using System.Text.Json;
using MinorShift.Emuera.GameData;
using MinorShift.Emuera.GameData.Expression;
using MinorShift.Emuera.GameData.Variable;
using MinorShift.Emuera.GameData.Function;
using J = System.Text.Json.JsonElement;

namespace MinorShift.Emuera.GameData
{
    internal sealed partial class StrForm
    {
        internal static StrFormTerm NativeFormat(string[] literals, IOperandTerm[] operands)
        {
            var form = new StrForm { strs = literals, terms = new IOperandTerm[operands.Length] };
            for (int i = 0; i < operands.Length; ++i)
                form.terms[i] = new FunctionMethodTerm(operands[i].IsInteger ? formatCurlyBrace : formatPercent,
                    new IOperandTerm[] { operands[i], null, null });
            return new StrFormTerm(form);
        }
    }
}

namespace MinorShift.Emuera.GameProc
{
    internal sealed partial class ErbLoader
    {
        private static readonly HashSet<string> Banks = new((
            "LOCAL ARG RESULT FLAG TFLAG TARGET MASTER ASSI PLAYER COUNT DAY TIME MONEY SELECTCOM PREVCOM " +
            "NEXTCOM ASSIPLAY ITEM GLOBAL UP DOWN PALAMLV EXPLV EJAC NOITEM LOSEBASE ITEMSALES PBAND BOUGHT " +
            "BASE MAXBASE ABL TALENT EXP MARK PALAM CFLAG TCVAR RELATION EQUIP TEQUIP SOURCE EX JUEL STAIN " +
            "GOTJUEL NOWEX DOWNBASE CUP CDOWN NAME CALLNAME NICKNAME MASTERNAME CSTR NO LOCALS ARGS RESULTS " +
            "STR SAVESTR TSTR GLOBALS ABLNAME TALENTNAME TRAINNAME ITEMNAME FLAGNAME TFLAGNAME CFLAGNAME " +
            "CHARANUM LINECOUNT ISTIMEOUT LASTLOAD_NO A B C D E F G H I J K L M N O P Q R S T U V W X Y Z").Split(' '));

        private static SingleTerm Literal(J x)
        {
            Typed(x, "Literal", "text");
            return new SingleTerm(Text(x.GetProperty("text")));
        }

        private static VariableTerm Variable(string bank, IOperandTerm[] indices, bool write, bool parameter = false)
        {
            var token = GlobalStatic.IdentifierDictionary.GetVariableToken(bank, null, true);
            Require(token != null && (Banks.Contains(bank) || token.IsPrivate) && !token.IsFloat
                    && !token.IsReference && (!write || (token.IsInteger && bank is not ("CHARANUM" or "LINECOUNT" or "ISTIMEOUT" or "LASTLOAD_NO") && !token.IsConst && !token.IsCalc)), "slot capability");
            int dimensions = (token.IsArray1D ? 1 : 0) + (token.IsCharacterData ? 1 : 0);
            Require(!token.IsArray2D && !token.IsArray3D && dimensions == indices.Length, "slot dimension");
            if (token.IsArray1D && !parameter && !token.IsPrivate && indices[^1] is SingleTerm index)
                Require(index.Int < token.GetLength(), "slot range");
            return new VariableTerm(token, indices);
        }

        private VariableTerm Slot(J value, bool write = false, bool parameter = false)
        {
            Typed(value, "Slot", "bank", "indices");
            string bank = Id(value.GetProperty("bank"));
            var args = Items(value.GetProperty("indices"), 2).Select<J, IOperandTerm>(i =>
            {
                if (i.ValueKind == JsonValueKind.Number) return new SingleTerm(Number(i, int.MaxValue));
                if (i.ValueKind == JsonValueKind.String)
                {
                    var index = Variable(Id(i), new IOperandTerm[] { new SingleTerm(0) }, false);
                    Require(index.IsInteger && !index.Identifier.IsPrivate && !index.Identifier.IsCharacterData, "index bank");
                    return index;
                }
                Typed(i, "Index", "value");
                Require(!write, "computed destination");
                return Integer(i.GetProperty("value"));
            }).ToArray();
            var term = Variable(bank, args, write, parameter);
            if (term.Identifier.IsPrivate)
                Require(args.Length == 1 && args[0] is SingleTerm idx && idx.Int < term.Identifier.GetLength(), "private index");
            return term;
        }

        private static OperatorCode Binary(string op) => op switch {
            "+" => OperatorCode.Plus, "-" => OperatorCode.Minus, "*" => OperatorCode.Mult,
            "/" => OperatorCode.Div, "%" => OperatorCode.Mod, "==" => OperatorCode.Equal,
            "!=" => OperatorCode.NotEqual, "<" => OperatorCode.Less, ">" => OperatorCode.Greater,
            "<=" => OperatorCode.LessEqual, ">=" => OperatorCode.GreaterEqual, "&&" => OperatorCode.And,
            "||" => OperatorCode.Or, "&" => OperatorCode.BitAnd, "|" => OperatorCode.BitOr,
            "^" => OperatorCode.BitXor, ">>" => OperatorCode.RightShift, "<<" => OperatorCode.LeftShift,
            _ => throw Reject("operator")
        };

        private IOperandTerm Operand(J x)
        {
            if (x.ValueKind == JsonValueKind.Number) return new SingleTerm(x.GetInt64());
            switch (Text(x.GetProperty("type")))
            {
                case "Slot": return Slot(x);
                case "Literal": return Literal(x);
                case "Method":
                    var (label, actuals) = Bind(x, true);
                    return UserDefinedMethodTerm.Create(label, actuals, out _) ?? throw Reject("method binding");
                case "Draw":
                    Typed(x, "Draw", "bound", "modulo");
                    long bound = x.GetProperty("bound").GetInt64();
                    J modulo = x.GetProperty("modulo");
                    Require(Config.CompatiRAND ? bound == 32768 && !Nil(modulo) : Nil(modulo), "random policy");
                    long limit = Nil(modulo) ? bound : modulo.GetInt64();
                    Require(limit > 0, "random limit");
                    return new VariableTerm(GlobalStatic.IdentifierDictionary.GetVariableToken("RAND", null, false),
                        new IOperandTerm[] { new SingleTerm(limit) });
                case "Expr":
                    Typed(x, "Expr", "op", "args");
                    string op = Text(x.GetProperty("op"));
                    var args = Items(x.GetProperty("args"), 2, 1).Select(Operand).ToArray();
                    if (args.Length == 1)
                    {
                        Require(args[0].IsInteger, "unary type");
                        return OperatorMethodManager.ReduceUnaryTerm(op switch {
                            "+" => OperatorCode.Plus, "-" => OperatorCode.Minus, "!" => OperatorCode.Not,
                            "~" => OperatorCode.BitNot, _ => throw Reject("unary operator")
                        }, args[0]);
                    }
                    Require(args[0].GetEraType() == args[1].GetEraType() && (args[0].IsInteger || op is "==" or "!="), "binary type");
                    return OperatorMethodManager.ReduceBinaryTerm(Binary(op), args[0], args[1]);
                default: throw Reject("unsupported operand");
            }
        }

        private IOperandTerm Integer(J x)
        {
            var term = Operand(x);
            Require(term.IsInteger, "integer required");
            return term;
        }

        private IOperandTerm Form(J x)
        {
            if (x.ValueKind == JsonValueKind.String) return new SingleTerm(Text(x));
            Typed(x, "Format", "fragments");
            var literals = new List<string> { "" };
            var values = new List<IOperandTerm>();
            bool literal = false;
            foreach (J part in Items(x.GetProperty("fragments"), 65536, 1))
            {
                if (part.ValueKind == JsonValueKind.String)
                {
                    Require(!literal, "adjacent literals");
                    literals[^1] = Text(part);
                    literal = true;
                }
                else
                {
                    values.Add(Operand(part));
                    literals.Add("");
                    literal = false;
                }
            }
            return StrForm.NativeFormat(literals.ToArray(), values.ToArray());
        }
    }
}
