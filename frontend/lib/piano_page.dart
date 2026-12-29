import 'dart:convert';
import 'package:material_ui/material_ui.dart';
import 'package:http/http.dart' as http;

class PianoPage extends StatefulWidget {
  const PianoPage({super.key});

  @override
  PianoPageState createState() => PianoPageState();
}

class PianoPageState extends State<PianoPage> {
  Map<String, dynamic>? datiPiano;
  List membriFamiglia = [];
  bool caricamento = false;
  int giornoSelezionato = 0; // 0 = Lunedì ... 6 = Domenica
  final Set<String> pastiCucinati = {};

  @override
  void initState() {
    super.initState();
    _inizializza();
  }

  Future<void> _inizializza() async {
    await caricaMembri();
    await generaPiano();
  }

  String _estraiDettaglioErrore(http.Response res, String fallback) {
    try {
      final decoded = jsonDecode(res.body);
      if (decoded is Map && decoded['detail'] != null) {
        return decoded['detail'].toString();
      }
    } catch (_) {}
    return fallback;
  }

  Future<void> caricaMembri() async {
    try {
      final res = await http.get(Uri.parse('http://127.0.0.1:8000/utenti'));
      if (!mounted) return;
      if (res.statusCode == 200) {
        final prima = _allergeniFamigliaUnificati().toSet();
        setState(() {
          membriFamiglia = jsonDecode(res.body);
          if (_allergeniFamigliaUnificati().toSet().difference(prima).isNotEmpty) {
            datiPiano = null;
            pastiCucinati.clear();
          }
        });
      }
    } catch (_) {}
  }

  List<String> _allergeniFamigliaUnificati() {
    final Set<String> tutti = {};
    for (final m in membriFamiglia) {
      final raw = m['allergeni'];
      if (raw is List) {
        for (final a in raw) {
          if (a != null && a.toString().trim().isNotEmpty) {
            tutti.add(a.toString().trim().toLowerCase());
          }
        }
      }
    }
    return tutti.toList()..sort();
  }

  Future<void> generaPiano() async {
    setState(() => caricamento = true);
    await caricaMembri();
    try {
      final res = await http.post(
        Uri.parse('http://127.0.0.1:8000/piano/genera'),
        headers: {'Content-Type': 'application/json'},
        body: jsonEncode({}),
      );
      if (!mounted) return;

      if (res.statusCode == 200) {
        final nuoviDati = jsonDecode(res.body);
        setState(() {
          datiPiano = nuoviDati;
          pastiCucinati.clear();
          caricamento = false;
        });
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text('Piano aggiornato in ${nuoviDati['tempo_esecuzione_ms'] ?? 0} ms'),
            duration: const Duration(seconds: 2),
            backgroundColor: const Color(0xFF10B981),
          ),
        );
      } else {
        setState(() => caricamento = false);
        final dettaglio = _estraiDettaglioErrore(res, 'Errore backend (${res.statusCode})');
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(dettaglio),
            backgroundColor: const Color(0xFFF59E0B),
          ),
        );
      }
    } catch (e) {
      if (!mounted) return;
      setState(() => caricamento = false);
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text('Errore connessione: $e'),
          backgroundColor: const Color(0xFFEF4444),
        ),
      );
    }
  }

  Future<void> segnaComeCucinato(String chiavePasto, Map<String, dynamic> ricetta) async {
    final int? dbId = ricetta['db_id'] is int ? ricetta['db_id'] as int : null;
    final String nomeRicetta = ricetta['nome'] ?? 'Pasto';
    final List ingredienti = ricetta['ingredienti'] ?? [];

    if (dbId == null) return;

    try {
      final res = await http.post(
        Uri.parse('http://127.0.0.1:8000/pasti/$dbId/cucina'),
        headers: {'Content-Type': 'application/json'},
        body: jsonEncode({
          'num_persone': membriFamiglia.isEmpty ? 1 : membriFamiglia.length,
          'ingredienti': ingredienti
              .map((ing) => {
                    'nome': ing['nome'],
                    'quantita': ((ing['quantita'] ?? 0) as num).toDouble(),
                    'unita': ing['unita'] ?? 'g',
                  })
              .toList(),
        }),
      );

      if (!mounted) return;

      if (res.statusCode == 200) {
        final dati = jsonDecode(res.body);
        final List scalati = dati['ingredienti_scalati'] ?? [];
        final List mancanti = dati['ingredienti_non_in_dispensa'] ?? [];

        setState(() => pastiCucinati.add(chiavePasto));

        if (scalati.isEmpty && mancanti.isNotEmpty) {
          ScaffoldMessenger.of(context).showSnackBar(
            SnackBar(
              content: Text(
                '"$nomeRicetta" segnato come cucinato, ma nessun ingrediente era presente in dispensa.',
              ),
              backgroundColor: const Color(0xFFEF4444),
            ),
          );
        } else if (mancanti.isNotEmpty) {
          final String nomiMancanti = mancanti.map((m) => m['ingrediente']).join(', ');
          ScaffoldMessenger.of(context).showSnackBar(
            SnackBar(
              content: Text(
                'Scalati ${scalati.length} ingredienti dalla dispensa. Mancavano: $nomiMancanti.',
              ),
              backgroundColor: const Color(0xFFF59E0B),
              duration: const Duration(seconds: 4),
            ),
          );
        } else {
          ScaffoldMessenger.of(context).showSnackBar(
            SnackBar(
              content: Text(
                '"$nomeRicetta" cucinato! Tutti gli ingredienti sono stati scalati (e le confezioni aperte).',
              ),
              backgroundColor: const Color(0xFF10B981),
            ),
          );
        }
      } else {
        final dettaglio = _estraiDettaglioErrore(
          res,
          'Errore backend /pasti/$dbId/cucina (${res.statusCode})',
        );
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(dettaglio),
            backgroundColor: const Color(0xFFF59E0B),
          ),
        );
      }
    } catch (_) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text('Errore di connessione al server Python.'),
          backgroundColor: Color(0xFFEF4444),
        ),
      );
    }
  }

  Future<void> sostituisciRicetta(String categoria) async {
    if (datiPiano == null) return;
    final String chiavePasto = 'g${giornoSelezionato}_$categoria';

    try {
      final res = await http.post(
        Uri.parse('http://127.0.0.1:8000/piano/sostituisci-ricetta'),
        headers: {'Content-Type': 'application/json'},
        body: jsonEncode({
          'giorno_numero': giornoSelezionato + 1,
          'categoria': categoria,
        }),
      );

      if (!mounted) return;

      if (res.statusCode == 200) {
        final data = jsonDecode(res.body);
        final Map<String, dynamic> giornoAggiornato =
            Map<String, dynamic>.from(data['giorno_aggiornato']);
        final String nomeNuova = data['nuova_ricetta']?['nome'] ?? 'Nuova ricetta';

        final List? listaGiorni = datiPiano?['piano_settimanale'] as List?;
        if (listaGiorni == null || giornoSelezionato >= listaGiorni.length) return;

        setState(() {
          listaGiorni[giornoSelezionato] = giornoAggiornato;
          pastiCucinati.remove(chiavePasto);
        });

        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text('Ricetta sostituita con: "$nomeNuova"'),
            duration: const Duration(seconds: 2),
            backgroundColor: const Color(0xFF10B981),
          ),
        );
      } else {
        final dettaglio = _estraiDettaglioErrore(res, 'Errore durante la sostituzione');
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text(dettaglio),
            backgroundColor: const Color(0xFFF59E0B),
          ),
        );
      }
    } catch (e) {
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text('Errore connessione: $e'),
          backgroundColor: const Color(0xFFEF4444),
        ),
      );
    }
  }

  void _mostraDialogSostituzione(Map<String, dynamic> ricetta) {
    final int? recipeId = ricetta['db_id'] is int ? ricetta['db_id'] as int : null;
    final List ingredienti = (ricetta['ingredienti'] as List? ?? [])
        .where((ing) => (ing['nome']?.toString().toLowerCase() ?? '') != 'acqua')
        .toList();

    if (recipeId == null || ingredienti.isEmpty) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(content: Text('Nessun ingrediente sostituibile disponibile per questa ricetta.')),
      );
      return;
    }

    final List<String> allergeniFamiglia = _allergeniFamigliaUnificati();

    int indexScelto = 0;
    bool invioInCorso = false;
    Map<String, dynamic>? risultatoApprovato;
    Map<String, dynamic>? risultatoBloccato;
    String? erroreRete;

    showDialog(
      context: context,
      builder: (ctx) {
        return StatefulBuilder(
          builder: (modalContext, setModalState) {
            // Le quantità restituite dal backend sono già scalate per tutta la famiglia
            final ingSelezionato = ingredienti[indexScelto];
            final String nomeOrig = ingSelezionato['nome']?.toString() ?? '';
            final double grammiOrig = ((ingSelezionato['quantita'] ?? 0) as num).toDouble();
            final String unitaOrig = ingSelezionato['unita']?.toString() ?? 'g';

            Future<void> inviaRichiesta() async {
              setModalState(() {
                invioInCorso = true;
                risultatoApprovato = null;
                risultatoBloccato = null;
                erroreRete = null;
              });

              try {
                final url = Uri.parse('http://127.0.0.1:8000/ricette/$recipeId/sostituisci');
                final res = await http.post(
                  url,
                  headers: {'Content-Type': 'application/json'},
                  body: jsonEncode({
                    'ingrediente_originale': nomeOrig,
                    'grammi_originali': grammiOrig > 0 ? grammiOrig : 50.0,
                    'allergeni_famiglia': allergeniFamiglia,
                    'contesto_ricetta': ricetta['nome'] ?? 'Ricetta settimanale',
                  }),
                );

                if (!modalContext.mounted) return;

                dynamic bodyDecoded;
                try {
                  bodyDecoded = jsonDecode(res.body);
                } catch (_) {
                  bodyDecoded = null;
                }

                if (res.statusCode == 200 && bodyDecoded is Map) {
                  setModalState(() {
                    risultatoApprovato = Map<String, dynamic>.from(bodyDecoded);
                    invioInCorso = false;
                  });
                } else if (res.statusCode == 422 && bodyDecoded is Map && bodyDecoded['detail'] is Map) {
                  setModalState(() {
                    risultatoBloccato = Map<String, dynamic>.from(bodyDecoded['detail']);
                    invioInCorso = false;
                  });
                } else {
                  setModalState(() {
                    erroreRete = 'Risposta inattesa dal backend (${res.statusCode}): ${res.body}';
                    invioInCorso = false;
                  });
                }
              } catch (_) {
                if (!modalContext.mounted) return;
                setModalState(() {
                  erroreRete = 'Errore di connessione al server FastAPI. Verifica che sia avviato.';
                  invioInCorso = false;
                });
              }
            }

            return AlertDialog(
              backgroundColor: Colors.white,
              surfaceTintColor: Colors.white,
              shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(20)),
              title: Row(
                children: [
                  Container(
                    padding: const EdgeInsets.all(8),
                    decoration: BoxDecoration(
                      color: const Color(0xFF0284C7).withValues(alpha:0.12),
                      borderRadius: BorderRadius.circular(10),
                    ),
                    child: const Icon(Icons.swap_horiz_rounded, color: Color(0xFF0284C7), size: 22),
                  ),
                  const SizedBox(width: 10),
                  const Expanded(
                    child: Text(
                      'Sostituisci Ingrediente (AI Safety)',
                      style: TextStyle(fontWeight: FontWeight.w800, fontSize: 16, color: Color(0xFF0F172A)),
                    ),
                  ),
                ],
              ),
              content: SizedBox(
                width: 480,
                child: SingleChildScrollView(
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        'Ricetta: ${ricetta['nome'] ?? ''}',
                        style: const TextStyle(fontSize: 13, fontWeight: FontWeight.w600, color: Color(0xFF475569)),
                      ),
                      const SizedBox(height: 12),
                      DropdownButtonFormField<int>(
                        initialValue: indexScelto,
                        isExpanded: true,
                        decoration: InputDecoration(
                          labelText: 'Scegli ingrediente da sostituire (dose totale)',
                          filled: true,
                          fillColor: const Color(0xFFF8FAFC),
                          border: OutlineInputBorder(
                            borderRadius: BorderRadius.circular(12),
                            borderSide: const BorderSide(color: Color(0xFFE2E8F0)),
                          ),
                        ),
                        items: List.generate(ingredienti.length, (i) {
                          final ing = ingredienti[i];
                          final double q = ((ing['quantita'] ?? 0) as num).toDouble();
                          return DropdownMenuItem(
                            value: i,
                            child: Text(
                              '${ing['nome']} (${q.round()}${ing['unita'] ?? 'g'})',
                              overflow: TextOverflow.ellipsis,
                            ),
                          );
                        }),
                        onChanged: invioInCorso
                            ? null
                            : (val) {
                                if (val != null) {
                                  setModalState(() {
                                    indexScelto = val;
                                    risultatoApprovato = null;
                                    risultatoBloccato = null;
                                    erroreRete = null;
                                  });
                                }
                              },
                      ),
                      const SizedBox(height: 12),
                      Container(
                        width: double.infinity,
                        padding: const EdgeInsets.all(10),
                        decoration: BoxDecoration(
                          color: allergeniFamiglia.isEmpty ? const Color(0xFFF1F5F9) : const Color(0xFFFEF2F2),
                          borderRadius: BorderRadius.circular(10),
                          border: Border.all(
                            color: allergeniFamiglia.isEmpty ? const Color(0xFFE2E8F0) : const Color(0xFFFECACA),
                          ),
                        ),
                        child: Row(
                          children: [
                            Icon(
                              Icons.verified_user_rounded,
                              size: 16,
                              color: allergeniFamiglia.isEmpty ? const Color(0xFF64748B) : const Color(0xFFDC2626),
                            ),
                            const SizedBox(width: 8),
                            Expanded(
                              child: Text(
                                allergeniFamiglia.isEmpty
                                    ? 'Nessun allergene familiare attivo.'
                                    : 'Hard Constraint attivi: ${allergeniFamiglia.join(', ')}',
                                style: TextStyle(
                                  fontSize: 12,
                                  fontWeight: FontWeight.w600,
                                  color: allergeniFamiglia.isEmpty ? const Color(0xFF475569) : const Color(0xFF991B1B),
                                ),
                              ),
                            ),
                          ],
                        ),
                      ),
                      if (invioInCorso) ...[
                        const SizedBox(height: 18),
                        const Center(
                          child: Column(
                            children: [
                              CircularProgressIndicator(),
                              SizedBox(height: 8),
                              Text(
                                'Controllo Cache Redis • AI • AllergenValidator...',
                                style: TextStyle(fontSize: 12, color: Color(0xFF64748B)),
                                textAlign: TextAlign.center,
                              ),
                            ],
                          ),
                        ),
                      ],
                      if (erroreRete != null) ...[
                        const SizedBox(height: 14),
                        Container(
                          width: double.infinity,
                          padding: const EdgeInsets.all(12),
                          decoration: BoxDecoration(
                            color: const Color(0xFFFEF3C7),
                            borderRadius: BorderRadius.circular(12),
                            border: Border.all(color: const Color(0xFFFCD34D)),
                          ),
                          child: Text(
                            erroreRete!,
                            style: const TextStyle(fontSize: 12.5, color: Color(0xFF92400E)),
                          ),
                        ),
                      ],
                      if (risultatoApprovato != null) ...[
                        const SizedBox(height: 14),
                        Container(
                          width: double.infinity,
                          padding: const EdgeInsets.all(14),
                          decoration: BoxDecoration(
                            color: const Color(0xFFECFDF5),
                            borderRadius: BorderRadius.circular(12),
                            border: Border.all(color: const Color(0xFF6EE7B7)),
                          ),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              Wrap(
                                alignment: WrapAlignment.spaceBetween,
                                crossAxisAlignment: WrapCrossAlignment.center,
                                spacing: 8,
                                runSpacing: 6,
                                children: [
                                  const Row(
                                    mainAxisSize: MainAxisSize.min,
                                    children: [
                                      Icon(Icons.check_circle, color: Color(0xFF059669), size: 18),
                                      SizedBox(width: 6),
                                      Text(
                                        'APPROVATO',
                                        style: TextStyle(
                                          fontWeight: FontWeight.w800,
                                          color: Color(0xFF065F46),
                                          fontSize: 13,
                                        ),
                                      ),
                                    ],
                                  ),
                                  Container(
                                    padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
                                    decoration: BoxDecoration(
                                      color: (risultatoApprovato!['from_cache'] == true)
                                          ? const Color(0xFFE0F2FE)
                                          : const Color(0xFFD1FAE5),
                                      borderRadius: BorderRadius.circular(6),
                                    ),
                                    child: Text(
                                      (risultatoApprovato!['from_cache'] == true)
                                          ? 'CACHE REDIS (HIT)'
                                          : 'LLM + DB USDA',
                                      style: TextStyle(
                                        fontSize: 10,
                                        fontWeight: FontWeight.w800,
                                        color: (risultatoApprovato!['from_cache'] == true)
                                            ? const Color(0xFF0369A1)
                                            : const Color(0xFF047857),
                                      ),
                                    ),
                                  ),
                                ],
                              ),
                              const SizedBox(height: 10),
                              Text(
                                'Sostituisci ${grammiOrig.round()}$unitaOrig di "$nomeOrig" con:',
                                style: const TextStyle(fontSize: 12.5, color: Color(0xFF065F46)),
                              ),
                              const SizedBox(height: 4),
                              Text(
                                '${risultatoApprovato!['grammi_equivalenti']}g di ${risultatoApprovato!['ingrediente_sostituto']}',
                                style: const TextStyle(
                                  fontSize: 16,
                                  fontWeight: FontWeight.w800,
                                  color: Color(0xFF0F172A),
                                ),
                              ),
                              const SizedBox(height: 6),
                              Text(
                                'Target kcal: ${risultatoApprovato!['kcal_target']} kcal • Scostamento macro: ${risultatoApprovato!['scostamento_macro_percentuale']}%',
                                style: const TextStyle(fontSize: 12, fontWeight: FontWeight.w600, color: Color(0xFF047857)),
                              ),
                              if (risultatoApprovato!['richiede_riallineamento_milp'] == true) ...[
                                const SizedBox(height: 6),
                                const Text(
                                  'Scostamento > ±5%: consigliato rigenerare il piano per riallineare i pasti successivi.',
                                  style: TextStyle(fontSize: 11.5, fontWeight: FontWeight.w700, color: Color(0xFFB45309)),
                                ),
                              ],
                              const Divider(height: 18, color: Color(0xFFA7F3D0)),
                              Text(
                                'Istruzioni adattate:\n${risultatoApprovato!['istruzioni_adattate'] ?? ''}',
                                style: const TextStyle(fontSize: 12, color: Color(0xFF064E3B)),
                              ),
                            ],
                          ),
                        ),
                      ],
                      if (risultatoBloccato != null) ...[
                        const SizedBox(height: 14),
                        Container(
                          width: double.infinity,
                          padding: const EdgeInsets.all(14),
                          decoration: BoxDecoration(
                            color: const Color(0xFFFEF2F2),
                            borderRadius: BorderRadius.circular(12),
                            border: Border.all(color: const Color(0xFFFCA5A5)),
                          ),
                          child: Column(
                            crossAxisAlignment: CrossAxisAlignment.start,
                            children: [
                              const Row(
                                children: [
                                  Icon(Icons.block_rounded, color: Color(0xFFDC2626), size: 18),
                                  SizedBox(width: 6),
                                  Text(
                                    'BLOCCATO PER SICUREZZA',
                                    style: TextStyle(
                                      fontWeight: FontWeight.w800,
                                      color: Color(0xFF991B1B),
                                      fontSize: 13,
                                    ),
                                  ),
                                ],
                              ),
                              const SizedBox(height: 8),
                              Text(
                                risultatoBloccato!['motivo_blocco'] ?? 'Allergene rilevato dal Safety Gate.',
                                style: const TextStyle(fontSize: 12.5, color: Color(0xFF7F1D1D), fontWeight: FontWeight.w600),
                              ),
                            ],
                          ),
                        ),
                      ],
                    ],
                  ),
                ),
              ),
              actionsPadding: const EdgeInsets.fromLTRB(16, 0, 16, 14),
              actions: [
                TextButton(
                  onPressed: () => Navigator.pop(ctx),
                  child: const Text('Chiudi', style: TextStyle(color: Color(0xFF64748B))),
                ),
                FilledButton.icon(
                  onPressed: invioInCorso ? null : inviaRichiesta,
                  icon: const Icon(Icons.security_rounded, size: 16),
                  label: const Text('Chiedi sostituto sicuro', style: TextStyle(fontWeight: FontWeight.bold)),
                  style: FilledButton.styleFrom(
                    backgroundColor: const Color(0xFF0284C7),
                    shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(10)),
                    padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
                  ),
                ),
              ],
            );
          },
        );
      },
    );
  }

  double _fattoreScalaMembro(Map<String, dynamic> membro) {
    if (membriFamiglia.isEmpty) return 1.0;
    final double tdeeTotale = membriFamiglia.fold(
      0.0,
      (sum, m) => sum + ((m['tdee_kcal'] ?? 0) as num).toDouble(),
    );
    if (tdeeTotale <= 0) return 1.0 / membriFamiglia.length;
    final double tdeeSingolo = ((membro['tdee_kcal'] ?? 0) as num).toDouble();
    return tdeeSingolo / tdeeTotale;
  }


  @override
  Widget build(BuildContext context) {
    final List giorni = datiPiano?['piano_settimanale'] ?? [];
    final String modalita = datiPiano?['modalita_risoluzione'] ?? 'strict';
    final double tempoMs = ((datiPiano?['tempo_esecuzione_ms'] ?? 0) as num).toDouble();
    final Map<String, dynamic>? giornoCorrente =
        giorni.isNotEmpty && giornoSelezionato < giorni.length ? giorni[giornoSelezionato] : null;

    return Scaffold(
      body: SafeArea(
        child: Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 920),
            child: Padding(
              padding: const EdgeInsets.fromLTRB(16, 16, 16, 0),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  // header
                  Wrap(
                    alignment: WrapAlignment.spaceBetween,
                    crossAxisAlignment: WrapCrossAlignment.center,
                    spacing: 12,
                    runSpacing: 10,
                    children: [
                      Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Row(
                            mainAxisSize: MainAxisSize.min,
                            children: [
                              Container(
                                padding: const EdgeInsets.all(8),
                                decoration: BoxDecoration(
                                  color: const Color(0xFF10B981).withValues(alpha:0.15),
                                  borderRadius: BorderRadius.circular(10),
                                ),
                                child: const Icon(Icons.calendar_month_rounded, color: Color(0xFF10B981), size: 22),
                              ),
                              const SizedBox(width: 10),
                              const Flexible(
                                child: Text(
                                  'Piano Settimanale',
                                  style: TextStyle(
                                    fontSize: 22,
                                    fontWeight: FontWeight.w800,
                                    color: Color(0xFF0F172A),
                                    letterSpacing: -0.5,
                                  ),
                                ),
                              ),
                            ],
                          ),
                          const SizedBox(height: 4),
                          Text(
                            datiPiano == null
                                ? 'Ottimizzazione 7 giorni con Google OR-Tools'
                                : 'Generato in ${tempoMs.toStringAsFixed(1)} ms',
                            style: const TextStyle(color: Color(0xFF64748B), fontSize: 12.5),
                          ),
                        ],
                      ),
                      FilledButton.icon(
                        onPressed: caricamento ? null : generaPiano,
                        icon: const Icon(Icons.auto_awesome, size: 18),
                        label: const Text('Rigenera Piano', style: TextStyle(fontWeight: FontWeight.bold)),
                        style: FilledButton.styleFrom(
                          backgroundColor: const Color(0xFF10B981),
                          foregroundColor: Colors.white,
                          padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 12),
                          shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(12)),
                        ),
                      ),
                    ],
                  ),

                

                  const SizedBox(height: 14),

                  // selettore giorni
                  if (giorni.isNotEmpty)
                    SizedBox(
                      height: 42,
                      child: ListView.separated(
                        scrollDirection: Axis.horizontal,
                        itemCount: giorni.length,
                        separatorBuilder: (_, _) => const SizedBox(width: 8),
                        itemBuilder: (context, index) {
                          final g = giorni[index];
                          final bool attivo = index == giornoSelezionato;
                          return ChoiceChip(
                            label: Text(g['giorno_nome'] ?? 'Giorno ${index + 1}'),
                            selected: attivo,
                            selectedColor: const Color(0xFF0F172A),
                            backgroundColor: Colors.white,
                            side: BorderSide(color: attivo ? const Color(0xFF0F172A) : const Color(0xFFE2E8F0)),
                            labelStyle: TextStyle(
                              color: attivo ? Colors.white : const Color(0xFF334155),
                              fontWeight: FontWeight.w700,
                              fontSize: 12.5,
                            ),
                            onSelected: (_) => setState(() => giornoSelezionato = index),
                          );
                        },
                      ),
                    ),

                  const SizedBox(height: 14),

                  // Riepilogo calorico del giorno
                  if (giornoCorrente != null) ...[
                    Container(
                      padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 12),
                      decoration: BoxDecoration(
                        color: Colors.white,
                        borderRadius: BorderRadius.circular(14),
                        border: Border.all(color: const Color(0xFFE2E8F0)),
                      ),
                      child: Row(
                        children: [
                          _statGiorno('Calorie', '${((giornoCorrente['kcal_totali'] ?? 0) as num).round()} kcal', const Color(0xFF0F172A)),
                          _statGiorno('Proteine', '${giornoCorrente['macro_totali']?['proteine_g'] ?? 0} g', const Color(0xFF0284C7)),
                          _statGiorno('Carbo', '${giornoCorrente['macro_totali']?['carboidrati_g'] ?? 0} g', const Color(0xFFD97706)),
                          _statGiorno('Grassi', '${giornoCorrente['macro_totali']?['grassi_g'] ?? 0} g', const Color(0xFF059669)),
                        ],
                      ),
                    ),
                    const SizedBox(height: 14),
                  ],

                  // Elenco dei 3 pasti  
                  Expanded(
                    child: caricamento
                        ? const Center(child: CircularProgressIndicator())
                        : giornoCorrente == null
                            ? const Center(child: Text('Nessun piano disponibile. Clicca su "Rigenera Piano".'))
                            : ListView(
                                padding: const EdgeInsets.only(bottom: 20),
                                children: [
                                  _cardPasto('colazione', 'COLAZIONE', giornoCorrente['pasti']?['colazione']),
                                  const SizedBox(height: 12),
                                  _cardPasto('pranzo', 'PRANZO', giornoCorrente['pasti']?['pranzo']),
                                  const SizedBox(height: 12),
                                  _cardPasto('cena', 'CENA', giornoCorrente['pasti']?['cena']),
                                ],
                              ),
                  ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }

  Widget _statGiorno(String label, String val, Color col) {
    return Expanded(
      child: Column(
        children: [
          FittedBox(
            fit: BoxFit.scaleDown,
            child: Text(val, style: TextStyle(fontSize: 15, fontWeight: FontWeight.w800, color: col)),
          ),
          const SizedBox(height: 2),
          Text(label, style: const TextStyle(fontSize: 11, color: Color(0xFF64748B))),
        ],
      ),
    );
  }

  Widget _cardPasto(String categoria, String etichettaCategoria, Map<String, dynamic>? ricetta) {
    if (ricetta == null) return const SizedBox.shrink();

    final String chiavePasto = 'g${giornoSelezionato}_$categoria';
    final bool giaCucinato = pastiCucinati.contains(chiavePasto);
    final List ingredienti = ricetta['ingredienti'] ?? [];
    final int numPersone = membriFamiglia.isEmpty ? 1 : membriFamiglia.length;

    return Container(
      padding: const EdgeInsets.all(16),
      decoration: BoxDecoration(
        color: Colors.white,
        borderRadius: BorderRadius.circular(16),
        border: Border.all(
          color: giaCucinato ? const Color(0xFF10B981) : const Color(0xFFE2E8F0),
          width: giaCucinato ? 1.5 : 1.0,
        ),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            etichettaCategoria,
            style: const TextStyle(
              fontSize: 11,
              fontWeight: FontWeight.w800,
              color: Color(0xFF10B981),
              letterSpacing: 0.6,
            ),
          ),
          const SizedBox(height: 4),
          Text(
            ricetta['nome'] ?? '',
            style: const TextStyle(
              fontSize: 17,
              fontWeight: FontWeight.w800,
              color: Color(0xFF0F172A),
            ),
          ),
          const SizedBox(height: 4),
          Text(
            '${((ricetta['kcal'] ?? 0) as num).round()} kcal ${numPersone > 1 ? 'totali' : '/porzione'}  •  P: ${ricetta['macro']?['proteine_g']}g  C: ${ricetta['macro']?['carboidrati_g']}g  G: ${ricetta['macro']?['grassi_g']}g',
            style: const TextStyle(fontSize: 12.5, color: Color(0xFF64748B), fontWeight: FontWeight.w500),
          ),
          const SizedBox(height: 12),

          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              OutlinedButton.icon(
                onPressed: () => _mostraDialogSostituzione(ricetta),
                icon: const Icon(Icons.swap_horiz_rounded, size: 16),
                label: const Text('Sostituisci ingrediente', style: TextStyle(fontWeight: FontWeight.bold, fontSize: 12)),
                style: OutlinedButton.styleFrom(
                  foregroundColor: const Color(0xFF0284C7),
                  side: const BorderSide(color: Color(0xFFBAE6FD)),
                  backgroundColor: const Color(0xFFF0F9FF),
                  padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
                  shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(10)),
                ),
              ),
              OutlinedButton.icon(
                onPressed: () => sostituisciRicetta(categoria),
                icon: const Icon(Icons.shuffle_rounded, size: 16),
                label: const Text('Cambia ricetta', style: TextStyle(fontWeight: FontWeight.bold, fontSize: 12)),
                style: OutlinedButton.styleFrom(
                  foregroundColor: const Color(0xFF7C3AED),
                  side: const BorderSide(color: Color(0xFFDDD6FE)),
                  backgroundColor: const Color(0xFFF5F3FF),
                  padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
                  shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(10)),
                ),
              ),
              giaCucinato
                  ? Container(
                      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
                      decoration: BoxDecoration(
                        color: const Color(0xFFD1FAE5),
                        borderRadius: BorderRadius.circular(10),
                      ),
                      child: const Row(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          Icon(Icons.check_circle, color: Color(0xFF059669), size: 18),
                          SizedBox(width: 6),
                          Text('Cucinato', style: TextStyle(color: Color(0xFF065F46), fontWeight: FontWeight.bold)),
                        ],
                      ),
                    )
                  : FilledButton.icon(
                      onPressed: () => segnaComeCucinato(chiavePasto, ricetta),
                      icon: const Icon(Icons.restaurant_menu, size: 16),
                      label: const Text('Segna come Cucinato', style: TextStyle(fontWeight: FontWeight.bold, fontSize: 12)),
                      style: FilledButton.styleFrom(
                        backgroundColor: const Color(0xFF0F172A),
                        foregroundColor: Colors.white,
                        padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
                        shape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(10)),
                      ),
                    ),
            ],
          ),

          const Divider(height: 22, color: Color(0xFFF1F5F9)),

          Text(
            'Ingredienti totali ($numPersone ${numPersone == 1 ? 'persona' : 'persone'}):',
            style: const TextStyle(fontSize: 12.5, fontWeight: FontWeight.w700, color: Color(0xFF334155)),
          ),
          const SizedBox(height: 8),
          Wrap(
            spacing: 8,
            runSpacing: 6,
            children: ingredienti.map((ing) {
              final double qtaTotale = ((ing['quantita'] ?? 0) as num).toDouble();
              return Container(
                padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
                decoration: BoxDecoration(
                  color: const Color(0xFFF8FAFC),
                  borderRadius: BorderRadius.circular(8),
                  border: Border.all(color: const Color(0xFFE2E8F0)),
                ),
                child: Text(
                  '${ing['nome']}: ${qtaTotale.round()}${ing['unita']}',
                  style: const TextStyle(fontSize: 12, fontWeight: FontWeight.w600, color: Color(0xFF334155)),
                ),
              );
            }).toList(),
          ),

          if (membriFamiglia.length > 1) ...[
            const SizedBox(height: 14),
            Container(
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(
                color: const Color(0xFFF0FDF4),
                borderRadius: BorderRadius.circular(10),
                border: Border.all(color: const Color(0xFFBBF7D0)),
              ),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  const Text(
                    'Porzionatura Individuale (scalata sul TDEE):',
                    style: TextStyle(fontSize: 12, fontWeight: FontWeight.w700, color: Color(0xFF166534)),
                  ),
                  const SizedBox(height: 6),
                  ...membriFamiglia.map((m) {
                    final double sk = _fattoreScalaMembro(m);
                    final int kcalMembro = (((ricetta['kcal'] ?? 0) as num).toDouble() * sk).round();
                    final String dettagliGrammi = ingredienti
                        .where((ing) => (ing['nome']?.toString().toLowerCase() ?? '') != 'acqua')
                        .map((ing) {
                          final g = (((ing['quantita'] ?? 0) as num).toDouble() * sk).round();
                          return '${ing['nome']} $g${ing['unita']}';
                        })
                        .join(', ');

                    return Padding(
                      padding: const EdgeInsets.only(top: 4),
                      child: Text(
                        '• ${m['nome']} (${(sk * 100).round()}% • ~$kcalMembro kcal): $dettagliGrammi',
                        style: const TextStyle(fontSize: 12, color: Color(0xFF14532D)),
                      ),
                    );
                  }),
                ],
              ),
            ),
          ],
        ],
      ),
    );
  }
}