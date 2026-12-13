"""Partie documentaire du RAG : Markdown -> morceaux -> vecteurs -> ChromaDB."""
import hashlib
import math
import re
import unicodedata
import zlib
from collections import Counter

from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings
from langchain_text_splitters import MarkdownHeaderTextSplitter

from src.config import DOSSIER_CONNAISSANCES, get_settings

_MOTS_VIDES = set(
    "le la les un une des de du d l et ou a au aux en dans sur pour par que qui quoi quel quelle "
    "quels quelles est sont ce cet cette ces se s ne pas plus il elle on je tu nous vous mon ma mes "
    "comment faire avec sans son sa ses y c n qu j m t athlete athletes the of and to".split()
)


class EmbeddingsLexical(Embeddings):
    """Vecteurs par hachage de mots : local, déterministe, sans téléchargement.

    Chaque mot (sans accent, tronqué à 6 lettres pour rapprocher blessure/blessures)
    incrémente une case du vecteur. Rapproche les textes qui partagent des MOTS ;
    pour rapprocher des SENS (synonymes), passer à EMBEDDINGS=minilm.
    """

    dimension = 2048

    def _vecteur(self, texte: str) -> list[float]:
        brut = unicodedata.normalize("NFKD", texte.lower())
        brut = "".join(ch for ch in brut if not unicodedata.combining(ch))
        mots = [m[:6] for m in re.findall(r"[a-z0-9]+", brut) if m not in _MOTS_VIDES]
        v = [0.0] * self.dimension
        for mot, n in Counter(mots).items():
            v[zlib.crc32(mot.encode()) % self.dimension] += 1 + math.log(n)
        norme = math.sqrt(sum(x * x for x in v))
        if norme == 0:  # texte vide : vecteur neutre, Chroma refuse la norme nulle
            v[0], norme = 1.0, 1.0
        return [x / norme for x in v]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._vecteur(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._vecteur(text)


class EmbeddingsMiniLM(Embeddings):
    """Modèle neuronal all-MiniLM-L6-v2 fourni avec Chroma (téléchargé au 1er usage)."""

    def __init__(self) -> None:
        from chromadb.utils.embedding_functions import DefaultEmbeddingFunction

        self._f = DefaultEmbeddingFunction()

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [[float(x) for x in v] for v in self._f(texts)]

    def embed_query(self, text: str) -> list[float]:
        return self.embed_documents([text])[0]


def charger_morceaux() -> list[Document]:
    """Découpe chaque fiche par titre : un morceau = une section cohérente."""
    decoupeur = MarkdownHeaderTextSplitter([("#", "titre"), ("##", "section")], strip_headers=False)
    morceaux = []
    for fichier in sorted(DOSSIER_CONNAISSANCES.glob("*.md")):
        for doc in decoupeur.split_text(fichier.read_text(encoding="utf-8")):
            titre = doc.metadata.get("titre", fichier.stem)
            section = doc.metadata.get("section")
            if section is None:  # en-tête de fiche : avertissement, pas du contenu utile
                continue
            # Le titre est répété dans le texte : il aide à retrouver le morceau
            morceaux.append(
                Document(
                    page_content=f"{titre} - {section}\n{doc.page_content}",
                    metadata={"source": fichier.name, "titre": titre, "section": section},
                )
            )
    return morceaux


def ouvrir_index() -> Chroma:
    """Ouvre l'index Chroma ; le construit si les fiches ou les embeddings ont changé.

    L'empreinte du contenu fait partie du nom de collection : modifier une fiche
    crée automatiquement un nouvel index, sans étape manuelle.
    """
    s = get_settings()
    morceaux = charger_morceaux()
    contenu = "\0".join(d.page_content for d in morceaux) + s.embeddings
    empreinte = hashlib.sha256(contenu.encode()).hexdigest()[:12]
    index = Chroma(
        collection_name=f"fiches_{empreinte}",
        embedding_function=EmbeddingsMiniLM() if s.embeddings == "minilm" else EmbeddingsLexical(),
        persist_directory=str(s.chroma_dir),
        collection_configuration={"hnsw": {"space": "cosine"}},
    )
    if not index.get(limit=1)["ids"]:
        # ids fixes : relancer ne crée pas de doublons
        index.add_documents(morceaux, ids=[f"{empreinte}-{i}" for i in range(len(morceaux))])
    return index


def rechercher(index: Chroma, question: str, k: int = 4, distance_max: float = 0.93) -> list[Document]:
    """Les k sections les plus proches ; au-delà de distance_max, hors sujet."""
    return [d for d, dist in index.similarity_search_with_score(question, k=k) if dist <= distance_max]
