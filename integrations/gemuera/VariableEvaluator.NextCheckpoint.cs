using MinorShift._Library;

namespace MinorShift.Emuera.GameData.Variable;

internal sealed partial class VariableEvaluator
{
    internal void NextInstallCheckpointRandom(MTRandom restored) => rand = restored;
}
